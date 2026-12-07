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
The joy_map tool around its walkthrough: Joy input, joy_node helper, exit.

The tool reads a live teleop session's pad when there is one and otherwise
runs a joy_node of its own, which it must stop however the session ends.
These tests run main() against a real ROS graph, with the terminal replaced
by a scripted screen and the helper process by a recorder.
"""

import curses
import os
from pathlib import Path
import signal
import subprocess
import sys
import types

from bluerobotics_teleop import joy_map_node, pad_paths
from bluerobotics_teleop.joy_map_node import (
    all_steps, joy_node_command, JoyMapNode, main, spawn_kwargs)
from conftest import (
    pad, PAD_FILES, pad_mapping, poll_until, Screen, TIMEOUT, walk_script)
import pytest
import rclpy
from rclpy.executors import SingleThreadedExecutor
from rclpy.signals import SignalHandlerOptions
from sensor_msgs.msg import Joy


def same(msg, other):
    return (msg is not None and list(msg.axes) == list(other.axes)
            and list(msg.buttons) == list(other.buttons))


@pytest.fixture(autouse=True)
def unmapped_steps():
    """Start and leave every test with no step mapped: they are module state."""
    for step in all_steps():
        step.result = None
    yield
    for step in all_steps():
        step.result = None


@pytest.fixture
def joy_map():
    """Yield a spinning step function and the tool's node: (spin, node)."""
    rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
    node = JoyMapNode()
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    yield (lambda: executor.spin_once(timeout_sec=0.002)), node
    executor.shutdown()
    node.destroy_node()
    rclpy.shutdown()


def test_the_node_buffers_the_latest_joy_message(joy_map, peer):
    spin, node = joy_map
    node.listen(f'{peer.namespace}/joy')
    publisher = peer.node.create_publisher(Joy, 'joy', 10)

    def step():
        spin()
        peer.spin_once()

    assert node.get_latest() is None
    poll_until(lambda: publisher.get_subscription_count() == 1,
               'the tool never subscribed to the Joy topic', step)
    publisher.publish(pad(buttons=(5,)))
    poll_until(lambda: same(node.get_latest(), pad(buttons=(5,))),
               'the pressed button never arrived', step)
    publisher.publish(pad(axes={4: 1.0}))
    poll_until(lambda: same(node.get_latest(), pad(axes={4: 1.0})),
               'the newer message never replaced the older one', step)
    node.clear_latest()
    assert node.get_latest() is None


def test_a_live_session_is_found_under_its_instance_name(joy_map, peer):
    """/<name>/joy counts once somebody publishes on it; /joy goes first."""
    spin, node = joy_map
    unpublished = f'{peer.namespace}/a_pad_nobody_plugged/joy'
    # Sorts ahead of /joy, as /blueboat/joy and /bluerov2/joy do.
    session = f'/a{peer.namespace}/joy'
    node.listen(unpublished)
    poll_until(lambda: unpublished in dict(node.get_topic_names_and_types()),
               'the subscription never showed in the graph', spin)
    assert node.live_joy_topic() != unpublished

    peer.node.create_publisher(Joy, session, 10)
    poll_until(lambda: node.live_joy_topic() == session,
               lambda: f'found {node.live_joy_topic()} instead of {session}', spin)
    peer.node.create_publisher(Joy, '/joy', 10)
    poll_until(lambda: node.live_joy_topic() == '/joy',
               lambda: f'found {node.live_joy_topic()} instead of /joy', spin)


def test_the_helper_is_joy_node_with_autorepeat(monkeypatch):
    """Without autorepeat an untouched pad is silent and the baseline starves."""
    command = joy_node_command()
    assert Path(command[0]).name == 'joy_node'
    assert os.access(command[0], os.X_OK)
    assert command[1:] == ['--ros-args', '-p', 'autorepeat_rate:=20.0']
    monkeypatch.setattr(sys, 'platform', 'win32')
    assert Path(joy_node_command()[0]).name == 'joy_node.exe'


@pytest.mark.parametrize('platform,expected', [
    ('win32', {}),
    ('darwin', {'start_new_session': True}),
])
def test_other_platforms_have_no_parent_death_tie(monkeypatch, platform, expected):
    """Only Linux can tie the helper to the tool; elsewhere exit cleans up."""
    monkeypatch.setattr(sys, 'platform', platform)
    assert spawn_kwargs() == expected


HELPER = 'import time; time.sleep(600)'


def running(pid):
    """Tell whether `pid` is still the stand in helper, not ended or reaped."""
    try:
        with open(f'/proc/{pid}/cmdline') as f:
            return HELPER in f.read()
    except FileNotFoundError:
        return False


@pytest.mark.skipif(not sys.platform.startswith('linux'),
                    reason='the parent death signal is a Linux primitive')
def test_on_linux_the_helper_dies_with_the_tool_however_it_dies():
    """Kill a stand in for the tool with SIGKILL: its helper still ends."""
    tool = subprocess.Popen(
        [sys.executable, '-c',
         'import subprocess, sys, time\n'
         'from bluerobotics_teleop.joy_map_node import spawn_kwargs\n'
         f'helper = subprocess.Popen([sys.executable, "-c", "{HELPER}"],\n'
         '                          **spawn_kwargs())\n'
         'print(helper.pid, flush=True)\n'
         'time.sleep(600)\n'],
        stdout=subprocess.PIPE, text=True)
    helper = None
    try:
        line = tool.stdout.readline()
        assert line, 'the stand in for the tool never started its helper'
        helper = int(line)
        assert running(helper)
        tool.kill()
        tool.wait(TIMEOUT)
        poll_until(lambda: not running(helper), 'the helper outlived the tool')
    finally:
        tool.kill()
        tool.wait(TIMEOUT)
        tool.stdout.close()
        if helper is not None and running(helper):
            os.kill(helper, signal.SIGKILL)


class Helper:
    """Stands in for the joy_node process: records its start and its end."""

    stubborn = False

    def __init__(self, command, **kwargs):
        self.command = command
        self.kwargs = kwargs
        self.calls = []

    def terminate(self):
        self.calls.append('terminate')

    def wait(self, timeout=None):
        self.calls.append('wait')
        if self.stubborn:
            raise subprocess.TimeoutExpired(self.command, timeout)

    def kill(self):
        self.calls.append('kill')


class Tool:
    """What a test needs of a main() run: its nodes, helpers and screen."""

    def __init__(self):
        self.nodes = []
        self.helpers = []
        self.screen = Screen()


@pytest.fixture
def tool(monkeypatch, naps, tmp_path):
    """
    Prepare main() to run in the test: no terminal, no process, own ROS_HOME.

    curses.wrapper hands the walkthrough the scripted screen, Popen records
    the helper instead of starting it, and the mapping goes to a temporary
    ROS_HOME rather than the user's.
    """
    tool = Tool()

    class Node(JoyMapNode):

        def __init__(self):
            super().__init__()
            tool.nodes.append(self)

    def popen(command, **kwargs):
        tool.helpers.append(Helper(command, **kwargs))
        return tool.helpers[-1]

    monkeypatch.setattr(joy_map_node, 'JoyMapNode', Node)
    monkeypatch.setattr(subprocess, 'Popen', popen)
    monkeypatch.setattr(curses, 'wrapper', lambda walkthrough: walkthrough(tool.screen))
    monkeypatch.setenv('ROS_HOME', str(tmp_path))
    yield tool
    rclpy.try_shutdown()   # only a test that failed inside main() needs it


@pytest.fixture
def empty_graph(monkeypatch):
    """
    Make the tool see no Joy publisher, whatever else runs in the domain.

    With nothing to discover there is nothing to wait for either, so the
    pause that lets discovery settle is skipped.
    """
    monkeypatch.setattr(JoyMapNode, 'live_joy_topic', lambda self: None)
    monkeypatch.setattr(joy_map_node, 'time',
                        types.SimpleNamespace(sleep=lambda seconds: None))


def test_with_no_pad_on_the_graph_the_tool_runs_its_own_joy_node(
        tool, empty_graph, peer, capsys):
    """It reads /joy from the helper and stops it when the user quits."""
    publisher = peer.node.create_publisher(Joy, '/joy', 10)

    def helper_publishes(screen):
        poll_until(lambda: tool.nodes[0].get_latest() is not None,
                   'the tool is not reading /joy',
                   step=lambda: (publisher.publish(pad()), peer.spin_once()))

    tool.screen = Screen([helper_publishes, 'q'])
    main([])
    helper, = tool.helpers
    assert helper.command == joy_node_command()
    assert helper.kwargs['stdout'] == helper.kwargs['stderr'] == subprocess.DEVNULL
    assert set(helper.kwargs) == {'stdout', 'stderr', *spawn_kwargs()}
    assert helper.calls == ['terminate', 'wait']
    assert not rclpy.ok()
    # Quitting without saving leaves the terminal as it was.
    assert capsys.readouterr().out == ''
    assert not pad_paths.user_pad_dir().exists()


def test_a_live_teleop_session_is_read_and_its_mapping_saved(tool, peer, capsys):
    """
    Next to a session the tool reads /<name>/joy and starts no second joy_node.

    The whole walkthrough runs over the topic, and what it saves under
    $ROS_HOME is what the launch then prefers.
    """
    publisher = peer.node.create_publisher(Joy, 'joy', 10)
    found = JoyMapNode.live_joy_topic

    def discovered(node):
        # The pause main() takes is a guess at discovery; wait for the fact.
        poll_until(lambda: found(node) is not None, 'the session never showed up')
        return found(node)

    def deliver(msg):
        node = tool.nodes[0]
        poll_until(lambda: publisher.get_subscription_count() == 1,
                   'the tool never subscribed to the session')
        publisher.publish(msg)
        poll_until(lambda: same(node.get_latest(), msg),
                   'a Joy message of the session never reached the walkthrough')

    tool.screen = Screen(walk_script() + ['s'], feed=deliver)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(JoyMapNode, 'live_joy_topic', discovered)
        main(['--ros-args', '--log-level', 'warn'])
    assert tool.helpers == []
    assert not rclpy.ok()

    user_dir = pad_paths.user_pad_dir()
    assert capsys.readouterr().out == (
        f'Pad mapping saved to {user_dir}/; relaunch teleop to use it '
        '(preferred over the shipped defaults)\n')
    for name in PAD_FILES:
        assert pad_paths.resolve_pad_file(name) == str(user_dir / name)
    assert pad_mapping(user_dir) == pad_mapping(pad_paths.shipped_pad_dir())


def test_ctrl_c_in_the_walkthrough_stops_the_helper_quietly(
        tool, empty_graph, monkeypatch, capsys):
    def interrupted(walkthrough):
        raise KeyboardInterrupt

    monkeypatch.setattr(curses, 'wrapper', interrupted)
    main([])
    assert tool.helpers[0].calls == ['terminate', 'wait']
    assert not rclpy.ok()
    assert capsys.readouterr().out == ''


def test_a_crash_in_the_walkthrough_still_stops_the_helper(
        tool, empty_graph, monkeypatch):
    def crashed(walkthrough):
        raise curses.error('addnstr() returned ERR')

    monkeypatch.setattr(curses, 'wrapper', crashed)
    with pytest.raises(curses.error):
        main([])
    assert tool.helpers[0].calls == ['terminate', 'wait']
    assert not rclpy.ok()


def test_a_helper_that_ignores_sigterm_is_killed(tool, empty_graph, monkeypatch):
    monkeypatch.setattr(Helper, 'stubborn', True)
    tool.screen = Screen(['q'])
    main([])
    assert tool.helpers[0].calls == ['terminate', 'wait', 'kill']


def test_without_curses_the_tool_says_what_to_install(tool, monkeypatch):
    """Windows ships no curses: exit with the remedy before touching ROS."""
    monkeypatch.setattr(joy_map_node, 'curses', None)
    with pytest.raises(SystemExit) as exit_info:
        main([])
    assert 'windows-curses' in str(exit_info.value)
    assert tool.nodes == [] and tool.helpers == []
