# Copyright 2026 Honu Robotics
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""
The axis_command tool: one body axis through the mixer, without a gamepad.

What goes out is checked twice. Over Gazebo transport, in a partition of its
own, a subscriber plays the vehicle and sees the hold and the stop. With the
transport and the clock replaced by recorders the same run is exact, message
by message, so the timeout, the stop signals and the warnings can be pinned
without waiting or racing a timer.
"""

import functools
import signal
import threading
import uuid

from bluerobotics_teleop import axis_command
from bluerobotics_teleop.axis_command import main, thruster_commands
from bluerobotics_teleop.instance import node_params
from conftest import CONFIG, poll_until
from gz.msgs.double_pb2 import Double
from gz.transport import Node
import pytest

ROV_TOPICS = [f'/bluerov2/thruster_{n}/cmd' for n in range(1, 7)]
STOPPED = 'Stopped: all thrusters at 0.'
NOBODY_LISTENS = ('Warning: no subscriber on some thruster topics; '
                  'is the sim running, and is --name right?')


@pytest.fixture(autouse=True)
def stop_signals_restored():
    """Restore the stop signals, which main() leaves ignored when it returns."""
    handlers = {sig: signal.getsignal(sig) for sig in (
        signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT)}
    yield
    for sig, handler in handlers.items():
        signal.signal(sig, handler)


def mixer(vehicle):
    return node_params(CONFIG / vehicle / 'mixer.yaml', 'twist_to_thrust')


def test_an_effort_on_one_axis_is_the_mixer_column_at_a_full_ceiling():
    """REP 103: yaw is counter clockwise, so the boat's starboard pushes."""
    assert thruster_commands(mixer('blueboat'), 'yaw', 0.5) == [
        ('prop_port/cmd', -0.5), ('prop_stbd/cmd', 0.5)]
    assert thruster_commands(mixer('blueboat'), 'x', -1.0) == [
        ('prop_port/cmd', -1.0), ('prop_stbd/cmd', -1.0)]


@pytest.mark.parametrize('axis,column', [
    ('x', 'gains_linear_x'), ('y', 'gains_linear_y'),
    ('z', 'gains_linear_z'), ('yaw', 'gains_angular_z')])
def test_each_axis_uses_its_own_gains(axis, column):
    params = mixer('bluerov2')
    assert thruster_commands(params, axis, 0.5) == [
        (topic, pytest.approx(0.5 * gain))
        for topic, gain in zip(params['thruster_topics'], params[column])]


class Vehicle:
    """Plays the simulated vehicle: thruster subscribers on Gazebo transport."""

    def __init__(self, topics):
        self.node = Node()
        self.lock = threading.Lock()
        self.commands = {topic: [] for topic in topics}
        for topic in topics:
            assert self.node.subscribe(
                Double, topic, functools.partial(self.receive, topic))

    def receive(self, topic, msg):
        with self.lock:
            self.commands[topic].append(msg.data)

    def received(self, topic):
        with self.lock:
            return list(self.commands[topic])


@pytest.fixture
def partition(monkeypatch):
    """Keep the test's Gazebo transport apart from any simulation running."""
    monkeypatch.setenv('GZ_PARTITION', f'teleop_test_{uuid.uuid4().hex[:12]}')


def test_the_vehicle_gets_the_effort_for_the_timeout_and_then_zeros(
        partition, capsys):
    """Over the wire, on the named instance: hold, then stop."""
    topics = {'/boat_b/prop_port/cmd': -0.5, '/boat_b/prop_stbd/cmd': 0.5}
    vehicle = Vehicle(topics)
    main(['yaw', '0.5', '--vehicle', 'blueboat', '--name', 'boat_b', '-t', '0.2'])
    for topic, effort in topics.items():
        poll_until(lambda: vehicle.received(topic)[-1:] == [0.0],
                   lambda: f'{topic} never stopped: {vehicle.received(topic)}')
        commands = vehicle.received(topic)
        held = commands.index(0.0)
        assert held >= 1 and commands[:held] == [effort] * held
        assert commands[held:] == [0.0] * (len(commands) - held)
    out = capsys.readouterr().out
    assert 'yaw +0.5 on /boat_b:' in out
    assert '  /boat_b/prop_port/cmd  -0.500\n  /boat_b/prop_stbd/cmd  +0.500' in out
    assert 'Holding 0.2 s (Ctrl+C stops early).' in out
    assert STOPPED in out
    assert NOBODY_LISTENS not in out


def test_a_thruster_nobody_listens_to_is_reported(partition, capsys):
    """A wrong --name publishes into the void: say so, and still stop."""
    vehicle = Vehicle(['/blueboat/prop_port/cmd', '/blueboat/prop_stbd/cmd'])
    main(['x', '0.5', '--vehicle', 'blueboat', '--name', 'boat_typo', '-t', '0.2'])
    out = capsys.readouterr().out
    assert NOBODY_LISTENS in out
    assert STOPPED in out
    assert vehicle.received('/blueboat/prop_port/cmd') == []


def test_a_name_that_makes_no_valid_topic_is_refused(partition, capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(['x', '0.5', '--vehicle', 'blueboat', '--name', 'two words'])
    assert exit_info.value.code == 2
    assert ('could not advertise: /two words/prop_port/cmd, '
            '/two words/prop_stbd/cmd') in capsys.readouterr().err


class Clock:
    """
    Stands in for the time module: sleeping is what moves the time.

    Counted in whole milliseconds so that ten 100 ms periods are exactly one
    second. Actions can be scheduled; each runs inside the sleep that
    reaches its time, which is where a signal finds the real tool.
    """

    def __init__(self):
        self.ms = 0
        self.schedule = []

    def monotonic(self):
        return self.ms / 1000

    def at(self, seconds, action):
        self.schedule.append((round(seconds * 1000), action))

    def sleep(self, seconds):
        self.ms += round(seconds * 1000)
        due = [entry for entry in self.schedule if entry[0] <= self.ms]
        for entry in due:
            self.schedule.remove(entry)
            entry[1]()


class Wire:
    """Stands in for Gazebo transport: records what each topic is sent."""

    def __init__(self, clock):
        self.clock = clock
        self.sent = {}
        self.listened = True
        self.delivers = lambda value: True

    def advertise(self, topic, msg_type):
        assert msg_type is Double
        self.sent[topic] = []
        return Publisher(self, topic)


class Publisher:

    def __init__(self, wire, topic):
        self.wire = wire
        self.topic = topic

    def valid(self):
        return True

    def has_connections(self):
        return self.wire.listened

    def publish(self, msg):
        self.wire.sent[self.topic].append((self.wire.clock.monotonic(), msg.data))
        return self.wire.delivers(msg.data)


@pytest.fixture
def wire(monkeypatch):
    """Run main() on a recorded transport and a clock that only it moves."""
    clock = Clock()
    wire = Wire(clock)
    monkeypatch.setattr(axis_command, 'time', clock)
    monkeypatch.setattr(axis_command, 'Node', lambda: wire)
    return wire


def periods(seconds):
    """Return the publish times of a phase lasting `seconds`, from zero."""
    return [n / axis_command.RATE_HZ
            for n in range(round(seconds * axis_command.RATE_HZ))]


def send_stop_signal(sig):
    """Deliver `sig` to the tool, or fail if that would take pytest down."""
    if signal.getsignal(sig) in (signal.SIG_DFL, signal.default_int_handler):
        pytest.fail(f'{signal.Signals(sig).name} is not handled by the tool')
    signal.raise_signal(sig)


def test_by_default_the_bluerov2_holds_for_one_second(wire, capsys):
    """No --vehicle, --name or --timeout: /bluerov2, 1 s of effort, zeros."""
    main(['x', '1'])
    assert list(wire.sent) == ROV_TOPICS
    gains = mixer('bluerov2')['gains_linear_x']
    hold, stop = periods(1.0), periods(axis_command.STOP_SEC)
    for topic, gain in zip(ROV_TOPICS, gains):
        assert wire.sent[topic] == (
            [(t, gain) for t in hold] + [(1.0 + t, 0.0) for t in stop])
    out = capsys.readouterr().out
    assert out.startswith('x +1 on /bluerov2:\n  /bluerov2/thruster_1/cmd  -1.000\n')
    assert 'Holding 1 s (Ctrl+C stops early).' in out
    assert out.endswith(STOPPED + '\n')
    assert NOBODY_LISTENS not in out


def test_the_heavy_loadout_drives_the_bluerov2_instance(wire):
    """Eight thrusters, same name: the heavy ROV is a loadout, not a model."""
    main(['z', '-0.5', '--vehicle', 'bluerov2_heavy', '-t', '0.1'])
    params = mixer('bluerov2_heavy')
    assert list(wire.sent) == [f'/bluerov2/{topic}' for topic in params['thruster_topics']]
    assert len(wire.sent) == 8
    for commands, gain in zip(wire.sent.values(), params['gains_linear_z']):
        assert commands[0] == (0.0, pytest.approx(-0.5 * gain))


@pytest.mark.parametrize('sig', [
    signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT])
def test_a_stop_signal_ends_an_endless_hold_with_zeros(wire, capsys, sig):
    """--timeout -1 holds until Ctrl+C, a kill or a hangup; the vehicle stops."""
    wire.clock.at(0.35, lambda: send_stop_signal(sig))
    main(['x', '0.5', '--vehicle', 'blueboat', '--timeout', '-1'])
    for commands in wire.sent.values():
        values = [value for _, value in commands]
        assert values == [0.5] * 4 + [0.0] * len(periods(axis_command.STOP_SEC))
    out = capsys.readouterr().out
    assert 'Holding until Ctrl+C.' in out
    assert STOPPED in out


def test_a_stop_signal_cuts_a_timed_hold_short(wire):
    wire.clock.at(0.15, lambda: send_stop_signal(signal.SIGINT))
    main(['x', '0.5', '--vehicle', 'blueboat', '--timeout', '10'])
    for commands in wire.sent.values():
        assert [value for _, value in commands][:3] == [0.5, 0.5, 0.0]


def test_a_second_signal_cannot_interrupt_the_stop(wire, capsys):
    """`ros2 run` forwards Ctrl+C twice: every zero still goes out."""
    wire.clock.at(0.15, lambda: send_stop_signal(signal.SIGINT))
    wire.clock.at(0.35, lambda: send_stop_signal(signal.SIGINT))
    wire.clock.at(0.45, lambda: send_stop_signal(signal.SIGTERM))
    main(['yaw', '1', '--vehicle', 'blueboat', '--timeout', '-1'])
    zeros = len(periods(axis_command.STOP_SEC))
    assert [value for _, value in wire.sent['/blueboat/prop_stbd/cmd']] == (
        [1.0] * 2 + [0.0] * zeros)
    assert STOPPED in capsys.readouterr().out


def test_a_zero_that_fails_to_publish_is_not_reported_as_a_stop(wire, capsys):
    wire.delivers = lambda value: value != 0.0
    main(['x', '0.5', '--vehicle', 'blueboat', '-t', '0.1'])
    out = capsys.readouterr().out
    assert ('Warning: a zero command failed to publish; '
            'thrusters may still be running.') in out
    assert STOPPED not in out


def test_missing_listeners_are_checked_after_the_hold(wire, capsys):
    """Discovery needs the hold to connect, so the check waits for its end."""
    wire.listened = False
    wire.clock.at(0.25, lambda: setattr(wire, 'listened', True))
    main(['x', '0.5', '--vehicle', 'blueboat', '-t', '0.3'])
    assert NOBODY_LISTENS not in capsys.readouterr().out


@pytest.mark.parametrize('arguments,complaint', [
    (['x', '1.5'], 'effort must be in [-1, 1]'),
    (['x', '-1.01'], 'effort must be in [-1, 1]'),
    (['x', '0.5', '--timeout', '0'], 'timeout must be positive, or -1'),
    (['x', '0.5', '-t', '-2'], 'timeout must be positive, or -1'),
    (['roll', '0.5'], "invalid choice: 'roll'"),
    (['x', '0.5', '--vehicle', 'wamv'], "invalid choice: 'wamv'"),
])
def test_bad_arguments_are_refused_before_anything_is_sent(
        wire, capsys, arguments, complaint):
    with pytest.raises(SystemExit) as exit_info:
        main(arguments)
    assert exit_info.value.code == 2
    assert complaint in capsys.readouterr().err
    assert wire.sent == {}
