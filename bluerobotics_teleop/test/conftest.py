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
Shared plumbing for the tests that run the nodes in process.

A node under test lives in the default rclpy context, configured through
ROS arguments exactly as its executable would be. The test talks to it from
a peer node in a context of its own, the way a second process would, under
a namespace no other test uses. Nothing sleeps to synchronize: every wait
polls a condition and fails with a message after TIMEOUT.

The joy_map walkthrough is a curses program; Screen stands in for its
window so a test can script the keys and the pad and read what is shown.
"""

import contextlib
import curses
import os
from pathlib import Path
import time
import uuid

from ament_index_python.packages import get_package_share_directory
from bluerobotics_teleop.instance import node_params
from bluerobotics_teleop.twist_to_thrust_node import TwistToThrust
from geometry_msgs.msg import Twist
import pytest
import rclpy
from rclpy.executors import SingleThreadedExecutor
from rclpy.signals import SignalHandlerOptions
from sensor_msgs.msg import Joy
from std_msgs.msg import Float64
import yaml

CONFIG = Path(get_package_share_directory('bluerobotics_teleop')) / 'config'
TIMEOUT = 20.0   # only a failing test waits this long

# The two files of a pad mapping and the node each one configures.
PAD_FILES = {'joystick.config.yaml': 'teleop_twist_joy_node',
             'twist_to_thrust.yaml': 'twist_to_thrust'}

# joy_node's view of a Logitech F310, the pad the shipped mapping is for.
F310_AXES = 8
F310_BUTTONS = 11


@pytest.fixture(scope='session', autouse=True)
def ros_logs_in_a_temporary_directory(tmp_path_factory):
    """Keep the log files of the nodes started here out of the user's ~/.ros."""
    with pytest.MonkeyPatch.context() as patch:
        if 'ROS_LOG_DIR' not in os.environ:
            patch.setenv('ROS_LOG_DIR', str(tmp_path_factory.mktemp('ros_log')))
        # A domain of its own: joy_map would find a pad publishing on /joy in
        # the user's domain, and these tests publish on /joy themselves.
        patch.setenv('ROS_DOMAIN_ID', str(int(uuid.uuid4().hex[:2], 16) % 33 + 67))
        yield


def poll_until(condition, message, step=lambda: time.sleep(0.005),
               timeout=TIMEOUT):
    """Run `step()` until `condition()` holds; fail with `message` on timeout."""
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            pytest.fail(message() if callable(message) else message)
        step()


def pad_mapping(directory):
    """Return the parameters of the mapping files in `directory`, by file."""
    return {name: node_params(Path(directory) / name, node)
            for name, node in PAD_FILES.items()}


def pad(buttons=(), axes=None, n_axes=F310_AXES, n_buttons=F310_BUTTONS):
    """Return the Joy message of a pad with `buttons` held and `axes` pushed."""
    msg = Joy()
    msg.axes = [0.0] * n_axes
    msg.buttons = [0] * n_buttons
    for index in buttons:
        msg.buttons[index] = 1
    for index, value in (axes or {}).items():
        msg.axes[index] = value
    return msg


class Peer:
    """The rest of the ROS graph: one node in a context of its own."""

    def __init__(self, namespace):
        self.namespace = namespace
        self.context = rclpy.Context()
        rclpy.init(context=self.context)
        self.node = rclpy.create_node(
            'peer', context=self.context, namespace=namespace)
        self.executor = SingleThreadedExecutor(context=self.context)
        self.executor.add_node(self.node)

    def spin_once(self, timeout_sec=0.005):
        self.executor.spin_once(timeout_sec=timeout_sec)

    def close(self):
        self.executor.shutdown()
        self.node.destroy_node()
        rclpy.try_shutdown(context=self.context)


@pytest.fixture
def peer():
    """Yield a Peer under a namespace unique to the test."""
    peer = Peer(f'/teleop_test_{uuid.uuid4().hex[:12]}')
    yield peer
    peer.close()


def ros_args(namespace, params, tmp_path):
    """Return the ROS arguments of a mixer: its namespace and parameters."""
    args = ['--ros-args', '-r', f'__ns:={namespace}']
    if params:
        path = tmp_path / 'params.yaml'
        path.write_text(yaml.safe_dump({'/**': {'ros__parameters': params}}))
        args += ['--params-file', str(path)]
    return args


@contextlib.contextmanager
def ros_configured(namespace, params, tmp_path):
    """Init the default context as the mixer's process would be started."""
    rclpy.init(args=ros_args(namespace, params, tmp_path),
               signal_handler_options=SignalHandlerOptions.NO)
    try:
        yield
    finally:
        rclpy.try_shutdown()


class CountingMixer(TwistToThrust):
    """The mixer, counting the inputs it has processed so a test can wait."""

    def __init__(self):
        self.processed = {'joy': 0, 'cmd_vel': 0}
        super().__init__()

    def joy_cb(self, msg):
        super().joy_cb(msg)
        self.processed['joy'] += 1

    def twist_cb(self, msg):
        super().twist_cb(msg)
        self.processed['cmd_vel'] += 1


class Rig:
    """A mixer and the peer that plays the pad, the sticks and the vehicle."""

    def __init__(self, peer, params):
        self.mixer = CountingMixer()
        self.executor = SingleThreadedExecutor()
        self.executor.add_node(self.mixer)
        self.peer = peer
        self.inputs = {'joy': peer.node.create_publisher(Joy, 'joy', 10),
                       'cmd_vel': peer.node.create_publisher(Twist, 'cmd_vel', 10)}
        # Relative names on both sides: the namespace alone binds the two.
        self.thrust = {topic: [] for topic in params['thruster_topics']}
        for topic, values in self.thrust.items():
            peer.node.create_subscription(
                Float64, topic, lambda msg, values=values: values.append(msg.data), 10)
        self.until(
            lambda: all(self.thrust.values()) and all(
                publisher.get_subscription_count() == 1
                and self.mixer.count_publishers(topic) == 1
                for topic, publisher in self.inputs.items()),
            'the mixer and the peer never found each other')

    def close(self):
        self.executor.shutdown()
        self.mixer.destroy_node()

    def spin(self):
        self.executor.spin_once(timeout_sec=0)
        self.peer.spin_once()

    def until(self, condition, message):
        poll_until(condition, message, step=self.spin)

    def send(self, topic, msg):
        """Publish `msg` and return once the mixer has processed it."""
        target = self.mixer.processed[topic] + 1
        self.inputs[topic].publish(msg)
        self.until(lambda: self.mixer.processed[topic] >= target,
                   f'the mixer never received the {topic} message')

    def joy(self, buttons=(), axes=None, **layout):
        self.send('joy', pad(buttons, axes, **layout))

    def twist(self, x=0.0, y=0.0, z=0.0, yaw=0.0):
        msg = Twist()
        msg.linear.x, msg.linear.y, msg.linear.z = x, y, z
        msg.angular.z = yaw
        self.send('cmd_vel', msg)

    def latest(self):
        return [values[-1] for values in self.thrust.values()]

    def reads(self, expected):
        return self.latest() == pytest.approx(expected)

    def driven_to(self, expected, **twist):
        """Keep the command fresh, as a held stick does, until thrust shows."""
        poll_until(lambda: self.reads(expected),
                   lambda: f'thrust never reached {expected}: {self.latest()}',
                   step=lambda: self.twist(**twist))

    def settles_at(self, expected, republished=3):
        """Wait for every thruster to read `expected`, then see it hold."""
        self.until(lambda: self.reads(expected),
                   lambda: f'thrust never reached {expected}: {self.latest()}')
        marks = [len(values) for values in self.thrust.values()]
        self.until(
            lambda: all(len(values) >= mark + republished
                        for values, mark in zip(self.thrust.values(), marks)),
            'the mixer stopped republishing')
        for values, mark, value in zip(self.thrust.values(), marks, expected):
            assert values[mark:] == pytest.approx([value] * len(values[mark:]))


class Screen:
    """
    A curses window that is a character grid, driven by a script of events.

    The walkthrough polls getch() once per loop, so each call takes the next
    event: a key (a one character string) is returned to the walkthrough, a
    Joy message is handed to `feed` (the pad moved), a function is called
    with the screen (to assert on what is shown at that moment) and None is
    a poll in which nothing happens. All but a key read as "no key". Once
    the script is over nothing happens anymore, and a walkthrough still
    polling after IDLE_POLLS fails the test instead of hanging it.
    """

    IDLE_POLLS = 1000

    def __init__(self, events=(), feed=None, rows=24, cols=80):
        self.events = list(events)
        self.feed = feed
        self.rows, self.cols = rows, cols
        self.grid = []
        self.idle = 0
        self.clear()

    def getmaxyx(self):
        return self.rows, self.cols

    def clear(self):
        self.grid = [[' '] * self.cols for _ in range(self.rows)]

    def addnstr(self, y, x, text, n, attr=0):
        if not (0 <= y < self.rows and 0 <= x < self.cols):
            raise curses.error(f'addnstr() outside the window: {y}, {x}')
        for offset, char in enumerate(text[:n][:self.cols - x]):
            self.grid[y][x + offset] = char

    def nodelay(self, flag):
        pass

    def refresh(self):
        pass

    def getch(self):
        if not self.events:
            self.idle += 1
            if self.idle > self.IDLE_POLLS:
                pytest.fail('the walkthrough kept waiting after the script '
                            f'ended, showing:\n{self.text()}')
            return -1
        event = self.events.pop(0)
        if isinstance(event, str):
            return ord(event)
        if isinstance(event, Joy):
            self.feed(event)
        elif event is not None:
            event(self)
        return -1

    def row(self, y):
        return ''.join(self.grid[y]).rstrip()

    def text(self):
        return '\n'.join(self.row(y) for y in range(self.rows))


def shows(text):
    """Return a script event asserting `text` is on the screen right now."""
    def check(screen):
        assert text in screen.text()
    return check


# What the walkthrough recommends on an F310, in the order it asks: RB,
# right stick up, left stick left, right stick left, left stick up, D pad
# up, D pad down.
F310_WALK = (
    pad(buttons=(5,)), pad(axes={4: 1.0}), pad(axes={0: 1.0}),
    pad(axes={3: 1.0}), pad(axes={1: 1.0}), pad(axes={7: 1.0}),
    pad(axes={7: -1.0}))


def walk_script(presses=F310_WALK, n_samples=20):
    """
    Return the events of a whole walkthrough, up to the summary screen.

    ENTER starts the baseline, the untouched pad repeats for its samples,
    then each step sees its control pushed and ENTER confirm it.
    """
    events = ['\n'] + [pad()] * n_samples + [None]
    for press in presses:
        events += [press, '\n']
    return events


@pytest.fixture
def naps(monkeypatch):
    """
    Take the terminal out of curses; return the pauses the code asked for.

    The walkthrough paces its polling with curses.napms and hides the cursor
    with curses.curs_set, and both need a real terminal. A test has none and
    no reason to wait, so the pauses are recorded instead of slept.
    """
    naps = []
    monkeypatch.setattr(curses, 'napms', naps.append)
    monkeypatch.setattr(curses, 'curs_set', lambda visibility: None)
    return naps
