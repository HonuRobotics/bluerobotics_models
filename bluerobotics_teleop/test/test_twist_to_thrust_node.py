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
The mixer node, driven over its topics: what the thrusters get for a pad.

Each test runs a TwistToThrust with the shipped configs under a namespace of
its own, publishes Joy and Twist messages to it and reads the per thruster
commands back, so the safety behavior the documentation promises (deadman,
command timeout, EPA ceiling, republish) is checked where a vehicle sees it.
"""

import contextlib
from pathlib import Path
import signal
import subprocess
import threading

from ament_index_python.packages import get_package_prefix
from bluerobotics_teleop.instance import node_params
from bluerobotics_teleop.twist_to_thrust_node import main, TwistToThrust
from conftest import CONFIG, poll_until, Rig, ros_args, ros_configured, TIMEOUT
import pytest
import rclpy
from rclpy.exceptions import InvalidTopicNameException
from std_msgs.msg import Float64

PAD_YAML = CONFIG / 'pad' / 'twist_to_thrust.yaml'

# The shipped F310 mapping: RB is the deadman, the D pad is the hat axis 7.
HOLD = (5,)
D_PAD_UP = {7: 1.0}
D_PAD_DOWN = {7: -1.0}


def shipped_params(vehicle, pad_file=True, **overrides):
    """Return the parameters the teleop launch hands the mixer for `vehicle`."""
    params = node_params(CONFIG / vehicle / 'mixer.yaml', 'twist_to_thrust')
    if pad_file:
        params.update(node_params(PAD_YAML, 'twist_to_thrust'))
    params.update(overrides)
    return params


@pytest.fixture
def start_mixer(peer, tmp_path):
    """
    Return a function starting the mixer of a vehicle, shipped configs loaded.

    The command timeout is a minute unless a test asks otherwise, so only
    the test about stale commands depends on how fast the machine is.
    """
    with contextlib.ExitStack() as stack:
        def start(vehicle='blueboat', **overrides):
            overrides.setdefault('cmd_timeout_sec', 60.0)
            params = shipped_params(vehicle, **overrides)
            stack.enter_context(ros_configured(peer.namespace, params, tmp_path))
            rig = Rig(peer, params)
            stack.callback(rig.close)
            return rig

        yield start


def test_no_thrust_until_the_deadman_is_held(start_mixer):
    """A command alone moves nothing; holding RB drives at the 20% ceiling."""
    rig = start_mixer()
    rig.twist(x=1.0)
    rig.settles_at([0.0, 0.0])
    rig.joy(buttons=HOLD)
    rig.settles_at([0.2, 0.2])


def test_releasing_the_deadman_zeroes_every_thruster(start_mixer):
    """Fresh commands keep arriving, yet nothing moves once RB is let go."""
    rig = start_mixer()
    rig.joy(buttons=HOLD)
    rig.twist(x=1.0)
    rig.settles_at([0.2, 0.2])
    rig.joy()
    rig.twist(x=1.0)
    rig.settles_at([0.0, 0.0])


def test_a_stale_command_zeroes_every_thruster(start_mixer):
    """With RB still held, thrust lasts only as long as commands arrive."""
    rig = start_mixer(cmd_timeout_sec=0.2)
    rig.joy(buttons=HOLD)
    rig.driven_to([0.2, 0.2], x=1.0)
    rig.settles_at([0.0, 0.0])
    rig.joy(buttons=HOLD)
    rig.settles_at([0.0, 0.0])
    rig.driven_to([0.2, 0.2], x=1.0)


@pytest.mark.parametrize('vehicle,twist,column', [
    ('blueboat', {'yaw': 1.0}, 'gains_angular_z'),
    ('bluerov2', {'x': 1.0}, 'gains_linear_x'),
    ('bluerov2', {'y': 1.0}, 'gains_linear_y'),
    ('bluerov2', {'z': 1.0}, 'gains_linear_z'),
    ('bluerov2', {'yaw': 1.0}, 'gains_angular_z'),
    ('bluerov2_heavy', {'z': -1.0}, 'gains_linear_z'),
])
def test_each_twist_axis_drives_through_its_gains_column(
        start_mixer, vehicle, twist, column):
    """Full stick on one axis reaches each thruster as its gain times 20%."""
    rig = start_mixer(vehicle)
    gains = shipped_params(vehicle)[column]
    assert any(gains), 'the vehicle has this motion'
    rig.joy(buttons=HOLD)
    rig.twist(**twist)
    effort = next(iter(twist.values()))
    rig.settles_at([gain * effort * 0.2 for gain in gains])


def test_a_motion_the_vehicle_lacks_moves_nothing(start_mixer):
    """The boat zeroes sway and heave in its gains, so they command no thrust."""
    rig = start_mixer('blueboat')
    rig.joy(buttons=HOLD)
    rig.twist(x=1.0)
    rig.settles_at([0.2, 0.2])
    rig.twist(y=1.0, z=1.0)
    rig.settles_at([0.0, 0.0])


def test_each_d_pad_click_moves_the_ceiling_by_10_percent(start_mixer):
    """A held D pad is one click, however many messages repeat it."""
    rig = start_mixer()
    rig.twist(x=1.0)
    rig.joy(buttons=HOLD)
    rig.settles_at([0.2, 0.2])
    for _ in range(3):   # joy_node autorepeats the held state
        rig.joy(buttons=HOLD, axes=D_PAD_UP)
    rig.settles_at([0.3, 0.3])
    rig.joy(buttons=HOLD)
    rig.joy(buttons=HOLD, axes=D_PAD_UP)
    rig.settles_at([0.4, 0.4])
    rig.joy(buttons=HOLD)
    rig.joy(buttons=HOLD, axes=D_PAD_DOWN)
    rig.settles_at([0.3, 0.3])


def test_the_ceiling_stops_at_full_thrust_and_at_one_step(start_mixer):
    """Clicking past either end changes nothing: 100% above, 10% below."""
    rig = start_mixer()
    rig.twist(x=1.0)
    rig.joy(buttons=HOLD)
    for percent in (30, 40, 50, 60, 70, 80, 90, 100, 100, 100):
        rig.joy(buttons=HOLD)
        rig.joy(buttons=HOLD, axes=D_PAD_UP)
        rig.settles_at([percent / 100] * 2, republished=1)
    for percent in (90, 80, 70, 60, 50, 40, 30, 20, 10, 10, 10):
        rig.joy(buttons=HOLD)
        rig.joy(buttons=HOLD, axes=D_PAD_DOWN)
        rig.settles_at([percent / 100] * 2, republished=1)


def test_d_pad_clicks_count_while_the_deadman_is_released(start_mixer):
    """The ceiling can be set before driving: clicks need no deadman."""
    rig = start_mixer()
    rig.twist(x=1.0)
    for _ in range(2):
        rig.joy()
        rig.joy(axes=D_PAD_UP)
    rig.settles_at([0.0, 0.0])
    rig.joy(buttons=HOLD, axes=D_PAD_UP)   # still held: not a third click
    rig.settles_at([0.4, 0.4])


def test_a_d_pad_made_of_buttons_steps_the_ceiling(start_mixer):
    """Mapped as buttons, a click is a press; the hat axis is then ignored."""
    up, down = 9, 10
    rig = start_mixer(axis_epa=-1, btn_epa_up=up, btn_epa_down=down)
    rig.twist(x=1.0)
    rig.joy(buttons=HOLD)
    for _ in range(3):   # held: one click
        rig.joy(buttons=HOLD + (up,))
    rig.settles_at([0.3, 0.3])
    rig.joy(buttons=HOLD)
    rig.joy(buttons=HOLD + (up,))
    rig.settles_at([0.4, 0.4])
    rig.joy(buttons=HOLD + (down,))
    rig.settles_at([0.3, 0.3])
    rig.joy(buttons=HOLD, axes=D_PAD_UP)
    rig.settles_at([0.3, 0.3])


def test_the_ceiling_start_and_step_are_parameters(start_mixer):
    rig = start_mixer(epa_initial=0.5, epa_step=0.25)
    rig.twist(x=1.0)
    rig.joy(buttons=HOLD)
    rig.settles_at([0.5, 0.5])
    for expected in (0.75, 1.0, 1.0):
        rig.joy(buttons=HOLD)
        rig.joy(buttons=HOLD, axes=D_PAD_UP)
        rig.settles_at([expected] * 2)
    for expected in (0.75, 0.5, 0.25, 0.25):
        rig.joy(buttons=HOLD)
        rig.joy(buttons=HOLD, axes=D_PAD_DOWN)
        rig.settles_at([expected] * 2)


def test_a_combined_maneuver_saturates_at_the_thruster_envelope(start_mixer):
    """At a 100% ceiling surge plus yaw asks one side for 2: it gets 1."""
    rig = start_mixer(epa_initial=1.0)
    rig.joy(buttons=HOLD)
    rig.twist(x=1.0, yaw=1.0)
    rig.settles_at([0.0, 1.0])
    rig.twist(x=-1.0, yaw=1.0)
    rig.settles_at([-1.0, 0.0])


def test_the_thruster_envelope_is_a_parameter(start_mixer):
    """The ceiling is a share of the forward limit; reverse has its own clamp."""
    rig = start_mixer(epa_initial=0.5, max_thrust_forward=0.5, max_thrust_reverse=-0.1)
    rig.joy(buttons=HOLD)
    rig.twist(x=1.0)
    rig.settles_at([0.25, 0.25])
    rig.twist(x=-1.0)
    rig.settles_at([-0.1, -0.1])


def test_a_pad_without_the_mapped_controls_is_ignored(start_mixer):
    """Two buttons and two axes: no deadman, no click, and no crash."""
    rig = start_mixer()
    rig.twist(x=1.0)
    rig.joy(buttons=(0, 1), axes={0: 1.0, 1: 1.0}, n_axes=2, n_buttons=2)
    rig.settles_at([0.0, 0.0])
    rig.joy(buttons=HOLD)
    rig.settles_at([0.2, 0.2])


def test_commands_are_republished_every_20_ms(start_mixer):
    """50 Hz, so a latched command downstream can never go stale."""
    rig = start_mixer()
    assert [timer.timer_period_ns for timer in rig.mixer.timers] == [20_000_000]
    rig.settles_at([0.0, 0.0], republished=10)   # with no input at all


def test_the_declared_input_defaults_are_the_shipped_pad_mapping(peer, tmp_path):
    """Without a pad file the mixer falls back to what config/pad ships."""
    params = shipped_params('blueboat', pad_file=False)
    with ros_configured(peer.namespace, params, tmp_path):
        mixer = TwistToThrust()
        for name, value in node_params(PAD_YAML, 'twist_to_thrust').items():
            assert mixer.get_parameter(name).value == value, name
        mixer.destroy_node()


@pytest.mark.parametrize('broken', [
    {'gains_linear_x': [1.0]},
    {'gains_angular_z': [-1.0, 1.0, 0.0]},
    {'thruster_topics': ['prop_port/cmd']},
])
def test_a_gain_matrix_that_does_not_match_the_thrusters_is_refused(
        broken, peer, tmp_path):
    params = shipped_params('blueboat', **broken)
    with ros_configured(peer.namespace, params, tmp_path):
        with pytest.raises(ValueError, match='same nonzero length'):
            TwistToThrust()


def test_an_unconfigured_mixer_refuses_to_start(peer, tmp_path):
    """No vehicle is built in: without a mixer config there is nothing to run."""
    with ros_configured(peer.namespace, {}, tmp_path):
        with pytest.raises((ValueError, InvalidTopicNameException)):
            TwistToThrust()


def listen_to_port_thruster(peer):
    """Return the list the peer fills with the boat's port commands."""
    received = []
    peer.node.create_subscription(
        Float64, 'prop_port/cmd', lambda msg: received.append(msg.data), 10)
    return received


def test_main_runs_the_mixer_until_ros_shuts_down(peer, tmp_path):
    """An external shutdown ends the node without an error."""
    args = ros_args(peer.namespace, shipped_params('blueboat'), tmp_path)
    received = listen_to_port_thruster(peer)
    errors = []

    def run():
        try:
            main(args=args)
        except Exception as error:
            errors.append(error)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    try:
        poll_until(lambda: received or not thread.is_alive(),
                   'main never published a command', step=peer.spin_once)
    finally:
        rclpy.try_shutdown()
        thread.join(TIMEOUT)
    assert not thread.is_alive()
    assert errors == []
    assert received and received[0] == 0.0


def test_the_executable_stops_cleanly_on_ctrl_c(peer, tmp_path):
    """The launch's executable runs under the namespace and exits 0 on SIGINT."""
    executable = (Path(get_package_prefix('bluerobotics_teleop'))
                  / 'lib' / 'bluerobotics_teleop' / 'twist_to_thrust')
    args = ros_args(peer.namespace, shipped_params('blueboat'), tmp_path)
    received = listen_to_port_thruster(peer)
    process = subprocess.Popen([str(executable), *args], text=True,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        poll_until(lambda: received or process.poll() is not None,
                   'the executable never published a command',
                   step=peer.spin_once)
        process.send_signal(signal.SIGINT)
        _, stderr = process.communicate(timeout=TIMEOUT)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
    assert received, stderr
    assert process.returncode == 0, stderr
    assert 'Traceback' not in stderr
