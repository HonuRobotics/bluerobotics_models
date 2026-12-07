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
The teleop launch file: which nodes it starts, where, and on what parameters.

The launch description is resolved for a set of arguments the way `ros2
launch` resolves it, but no process is started: the tests read the actions
it yields, the namespace they run under and the parameters each node is
handed. The last test closes the loop and runs the mixer on exactly those
parameters, with a mapping joy_map saved.
"""

from pathlib import Path

from ament_index_python.packages import get_package_share_directory
from bluerobotics_teleop.instance import node_params
from bluerobotics_teleop.joy_map_node import all_steps, MappingResult, save_configs
from conftest import CONFIG, Rig, ros_configured
from launch import LaunchContext
from launch.actions import GroupAction, LogInfo
from launch.launch_description_sources import load_python_launch_file_as_module
from launch.utilities import perform_substitutions
from launch_ros.actions import Node, PushRosNamespace
import pytest

LAUNCH_FILE = (Path(get_package_share_directory('bluerobotics_teleop'))
               / 'launch' / 'teleop.launch.py')
MIXER = 'twist_to_thrust'
STICKS = 'teleop_twist_joy_node'


class Stack:
    """What the launch file yields for one set of arguments."""

    def __init__(self, module, arguments):
        created = []

        def record(**kwargs):
            created.append(kwargs)
            return Node(**kwargs)

        module.Node = record
        self.context = LaunchContext()
        self.context.launch_configurations.update(arguments)
        actions = []
        for entity in module.generate_launch_description().entities:
            actions += entity.execute(self.context) or []
        self.log, = (a for a in actions if isinstance(a, LogInfo))
        group, = (a for a in actions if isinstance(a, GroupAction))
        self.grouped = group.get_sub_entities()
        self.nodes = {kwargs['name']: kwargs for kwargs in created}

    def text(self, substitutions):
        return perform_substitutions(self.context, substitutions)

    def namespace(self):
        """Return the namespace pushed ahead of every node of the group."""
        index, push = next((i, a) for i, a in enumerate(self.grouped)
                           if isinstance(a, PushRosNamespace))
        nodes = [i for i, a in enumerate(self.grouped) if isinstance(a, Node)]
        assert len(nodes) == len(self.nodes) and min(nodes) > index
        return self.text(push.namespace)

    def executables(self):
        return [(a.node_package, a.node_executable)
                for a in self.grouped if isinstance(a, Node)]

    def parameters(self, node):
        """Return the parameters of `node`, later dictionaries winning."""
        merged = {}
        for parameters in self.nodes[node]['parameters']:
            merged.update(parameters)
        return merged


@pytest.fixture
def launch(monkeypatch, tmp_path):
    """Return a function resolving the launch file; $ROS_HOME starts empty."""
    monkeypatch.setenv('ROS_HOME', str(tmp_path))
    module = load_python_launch_file_as_module(str(LAUNCH_FILE))
    return lambda **arguments: Stack(module, arguments)


def test_the_arguments_are_the_documented_ones():
    module = load_python_launch_file_as_module(str(LAUNCH_FILE))
    arguments = {a.name: a for a in module.generate_launch_description().get_launch_arguments()}
    defaults = {name: perform_substitutions(LaunchContext(), a.default_value)
                for name, a in arguments.items()}
    assert defaults == {'vehicle': 'bluerov2', 'name': '', 'device_id': '0'}
    assert arguments['vehicle'].choices == ['bluerov2', 'bluerov2_heavy', 'blueboat']


@pytest.mark.parametrize('vehicle,instance', [
    ('bluerov2', 'bluerov2'), ('bluerov2_heavy', 'bluerov2'), ('blueboat', 'blueboat')])
def test_without_a_name_the_stack_binds_to_the_vehicle_own_instance(
        launch, vehicle, instance):
    """Three nodes under /<name>, the mixer on the vehicle's own matrix."""
    stack = launch(vehicle=vehicle)
    assert stack.namespace() == instance
    assert stack.executables() == [
        ('joy', 'joy_node'), ('teleop_twist_joy', 'teleop_node'),
        ('bluerobotics_teleop', 'twist_to_thrust')]
    assert stack.parameters(MIXER) == {
        **node_params(CONFIG / vehicle / 'mixer.yaml', MIXER),
        **node_params(CONFIG / 'pad' / 'twist_to_thrust.yaml', MIXER),
        'use_sim_time': True}
    assert stack.text(stack.log.msg) == (
        f'Teleop for {vehicle} bound to /{instance}, pad 0, '
        f'mapping {CONFIG / "pad" / "joystick.config.yaml"}')


def test_the_default_vehicle_is_the_bluerov2(launch):
    assert launch().namespace() == 'bluerov2'
    assert launch().parameters(MIXER)['thruster_topics'] == node_params(
        CONFIG / 'bluerov2' / 'mixer.yaml', MIXER)['thruster_topics']


def test_a_named_instance_on_a_second_pad(launch):
    """Two boats, two stacks: each under its name, each on its own gamepad."""
    stack = launch(vehicle='blueboat', name='boat_b', device_id='1')
    assert stack.namespace() == 'boat_b'
    assert stack.parameters('joy_node')['device_id'] == 1
    assert 'bound to /boat_b, pad 1,' in stack.text(stack.log.msg)
    # Relative topics, so the namespace alone puts them on this instance.
    assert stack.parameters(MIXER)['thruster_topics'] == ['prop_port/cmd', 'prop_stbd/cmd']


def test_a_held_stick_refreshes_the_command_faster_than_it_goes_stale(launch):
    """joy_node repeats the pad state well within the mixer's command timeout."""
    stack = launch()
    period = 1.0 / stack.parameters('joy_node')['autorepeat_rate']
    assert period < stack.parameters(MIXER)['cmd_timeout_sec'] / 2


def test_every_node_runs_on_simulation_time(launch):
    stack = launch()
    assert set(stack.nodes) == {'joy_node', STICKS, MIXER}
    for node in stack.nodes:
        assert stack.parameters(node)['use_sim_time'] is True, node


def test_the_shipped_mapping_is_used_until_joy_map_has_saved_one(launch):
    stack = launch()
    shipped = CONFIG / 'pad' / 'joystick.config.yaml'
    assert stack.parameters(STICKS) == {
        **node_params(shipped, STICKS), 'use_sim_time': True}
    assert f'mapping {shipped}' in stack.text(stack.log.msg)


def user_mapping(ros_home):
    """Save a mapping no F310 default matches; return its directory."""
    steps = all_steps()
    results = [MappingResult('button', 0), MappingResult('axis', 1, -1.0),
               MappingResult('axis', 2, 1.0), MappingResult('axis', 5, 1.0),
               MappingResult('axis', 6, -1.0),
               MappingResult('button', 3), MappingResult('button', 4)]
    for step, result in zip(steps, results):
        step.result = result
    directory = ros_home / 'bluerobotics_teleop' / 'pad'
    try:
        save_configs(steps, str(directory))
    finally:
        for step in steps:
            step.result = None
    return directory


def test_a_mapping_saved_by_joy_map_wins_over_the_shipped_one(launch, tmp_path):
    """Both nodes get the user's controls, and the log says which file."""
    directory = user_mapping(tmp_path)
    stack = launch(vehicle='blueboat')
    sticks = stack.parameters(STICKS)
    assert sticks['enable_button'] == 0
    assert sticks['axis_linear']['x'] == 1 and sticks['scale_linear']['x'] == -1.0
    mixer = stack.parameters(MIXER)
    assert (mixer['btn_deadman'], mixer['btn_epa_up'], mixer['btn_epa_down']) == (0, 3, 4)
    assert mixer['axis_epa'] == -1
    assert mixer['thruster_topics'] == ['prop_port/cmd', 'prop_stbd/cmd']
    assert stack.text(stack.log.msg).endswith(
        f'mapping {directory / "joystick.config.yaml"}')


def test_an_unknown_vehicle_is_refused(launch):
    with pytest.raises(RuntimeError, match='wamv'):
        launch(vehicle='wamv')


def test_the_mixer_drives_the_instance_on_what_the_launch_hands_it(
        launch, peer, tmp_path):
    """
    From a saved mapping to thrust: the launch's parameters, in its namespace.

    The mixer runs in process on the parameter dictionaries and the namespace
    the launch resolved, so a key the node does not declare, or a namespace
    that is not pushed, shows as a boat that does not move. Wall time stands
    in for the simulation clock, which nothing publishes here.
    """
    user_mapping(tmp_path)
    stack = launch(vehicle='blueboat', name=peer.namespace.lstrip('/'))
    params = {**stack.parameters(MIXER), 'use_sim_time': False}
    with ros_configured(f'/{stack.namespace()}', params, tmp_path):
        rig = Rig(peer, params)
        try:
            rig.twist(x=1.0)
            rig.joy(buttons=(5,))            # the shipped deadman: not mapped
            rig.settles_at([0.0, 0.0])
            rig.joy(buttons=(0,))            # the user's deadman
            rig.settles_at([0.2, 0.2])
            rig.joy(buttons=(0, 3))          # the user's EPA up
            rig.settles_at([0.3, 0.3])
        finally:
            rig.close()
