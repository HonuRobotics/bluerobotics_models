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
"""configure_vehicle.py: every config artifact from one config, at any time."""

import os
from pathlib import Path
import subprocess
import tempfile
import xml.etree.ElementTree as ET

from ament_index_python.packages import (get_package_prefix,
                                         get_package_share_directory)
import yaml

GZ_SHARE = Path(get_package_share_directory('blueboat_gazebo'))
DESC_SHARE = Path(get_package_share_directory('blueboat_description'))
TOOL = (Path(get_package_prefix('blueboat_gazebo')) / 'lib' / 'blueboat_gazebo'
        / 'configure_vehicle.py')
DEFAULT_CONFIG = DESC_SHARE / 'config' / 'blueboat.yaml'


def configure(config_path, out_dir):
    """Run the tool; fail the test with its stderr."""
    out = subprocess.run([str(TOOL), '--config', str(config_path), '--out-dir', str(out_dir)],
                         capture_output=True, text=True, timeout=180)
    assert out.returncode == 0, f'configure_vehicle failed:\n{out.stderr}'
    return Path(out_dir)


def kit_config(parts=()):
    """
    Return the tests' own vehicle.

    The shipped hull and namespace, every slot filling with its default, plus
    parts. Independent of what the shipped config fits, so these tests follow
    the tool's behavior rather than the current product.
    """
    cfg = yaml.safe_load(DEFAULT_CONFIG.read_text())
    cfg['slot_defaults'] = True
    cfg['parts'] = [dict(p) for p in parts]
    return cfg


def links(urdf_path):
    return {li.get('name') for li in ET.parse(urdf_path).getroot().findall('link')}


def test_default_config_reproduces_the_installed_artifacts(tmp_path):
    """Run on the shipped config, the tool regenerates what the build installed."""
    out = configure(DEFAULT_CONFIG, tmp_path / 'v')
    for name in ('blueboat.urdf', 'blueboat.gazebo.urdf', 'model.sdf', 'model.config',
                 'ros_gz_bridge.yaml', 'robot_description.yaml'):
        assert (out / name).is_file(), f'{name} not generated'
    assert links(out / 'blueboat.urdf') == links(DESC_SHARE / 'urdf' / 'blueboat.urdf')
    assert yaml.safe_load((out / 'ros_gz_bridge.yaml').read_text()) == \
        yaml.safe_load((GZ_SHARE / 'config' / 'ros_gz_bridge.yaml').read_text())
    generated = ET.parse(out / 'model.sdf').getroot()
    installed = ET.parse(GZ_SHARE / 'models' / 'blueboat' / 'model.sdf').getroot()
    assert [s.get('name') for s in generated.iter('sensor')] == \
        [s.get('name') for s in installed.iter('sensor')]
    assert len(list(generated.iter('plugin'))) == len(list(installed.iter('plugin')))
    # The generated model merges the generated Gazebo flavoured URDF.
    uri = next(generated.iter('include')).find('uri').text
    assert uri == f'file://{out / "blueboat.gazebo.urdf"}'
    # Same parts in both flavours; only the glTF visual orientation differs.
    assert links(out / 'blueboat.gazebo.urdf') == links(out / 'blueboat.urdf')
    gz_root = ET.parse(out / 'blueboat.gazebo.urdf').getroot()
    ros_root = ET.parse(out / 'blueboat.urdf').getroot()
    gz_rpys = {v.find('origin').get('rpy') for v in gz_root.iter('visual')
               if v.find('geometry/mesh') is not None}
    ros_rpys = {v.find('origin').get('rpy') for v in ros_root.iter('visual')
                if v.find('geometry/mesh') is not None}
    # legacy exports, and profile axes deliveries (axes="gltf" in part_visual)
    assert ros_rpys <= {'0 0 0', '0 0 1.5708'}
    assert gz_rpys <= {'1.5708 0 0', '1.5708 0 1.5708'}


def test_custom_config_flows_to_every_artifact(tmp_path):
    """A different config changes URDF, model and bridge consistently."""
    cfg = kit_config([{'slot': 'ping_mount', 'type': 'none'},
                      {'slot': 'mast', 'type': 'blueboat_antenna_mast'}])
    config = tmp_path / 'custom.yaml'
    config.write_text(yaml.safe_dump(cfg, sort_keys=False))
    out = configure(config, tmp_path / 'v')
    urdf_links = links(out / 'blueboat.urdf')
    assert 'mast' in urdf_links and 'ping' not in urdf_links
    # Only what the boat carries on board is left.
    sensors = {s.get('name') for s in ET.parse(out / 'model.sdf').getroot().iter('sensor')}
    assert sensors == {'imu', 'magnetometer', 'gps'}
    bridge = yaml.safe_load((out / 'ros_gz_bridge.yaml').read_text())
    topics = {e['ros_topic_name'] for e in bridge}
    assert '/blueboat/ping/range' not in topics
    assert '/blueboat/prop_port/cmd' in topics


def test_drivetrain_follows_the_config(tmp_path):
    """A renamed or removed propeller moves or drops its Thruster and bridge topic."""
    cfg = kit_config([{'slot': 'prop_port', 'type': 'none'},
                      {'slot': 'prop_stbd', 'type': 't200_prop_cw', 'name': 'right'}])
    config = tmp_path / 'custom.yaml'
    config.write_text(yaml.safe_dump(cfg, sort_keys=False))
    out = configure(config, tmp_path / 'v')
    model = ET.parse(out / 'model.sdf').getroot()
    thrusters = [p for p in model.iter('plugin') if p.get('name').endswith('Thruster')]
    assert [t.find('joint_name').text for t in thrusters] == ['right_joint']
    assert thrusters[0].find('topic').text == 'blueboat/right/cmd'
    topics = {e['ros_topic_name'] for e in
              yaml.safe_load((out / 'ros_gz_bridge.yaml').read_text())}
    assert '/blueboat/right/cmd' in topics
    assert not any(t.endswith('prop_port/cmd') for t in topics)


def test_base_name_flows_to_the_model(tmp_path):
    """The config's base.name is the root link on the Gazebo side too."""
    cfg = yaml.safe_load(DEFAULT_CONFIG.read_text())
    cfg['base'] = {'type': 'blueboat_chassis', 'name': 'hull'}
    config = tmp_path / 'custom.yaml'
    config.write_text(yaml.safe_dump(cfg, sort_keys=False))
    out = configure(config, tmp_path / 'v')
    assert 'hull' in links(out / 'blueboat.urdf')
    model = ET.parse(out / 'model.sdf').getroot()
    assert model.find('.//link[@name="hull_displacement"]/pose').get('relative_to') == 'hull'
    assert {j.find('parent').text for j in model.findall('.//joint')} == {'hull'}
    hydro = next(p for p in model.iter('plugin') if p.get('name').endswith('Hydrodynamics'))
    assert hydro.find('link_name').text == 'hull'
    out = subprocess.run(['gz', 'sdf', '-k', str(out / 'model.sdf')],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0 and 'Valid' in out.stdout, out.stderr


def test_mismatched_config_fails_with_the_reason(tmp_path):
    """A slot entry that matches nothing fails the tool (and so the launch)."""
    cfg = kit_config([{'slot': 'pingg', 'of': 'ping_mount', 'type': 'none'}])
    config = tmp_path / 'custom.yaml'
    config.write_text(yaml.safe_dump(cfg, sort_keys=False))
    out = subprocess.run([str(TOOL), '--config', str(config), '--out-dir', str(tmp_path / 'v')],
                         capture_output=True, text=True, timeout=180)
    assert out.returncode != 0 and "'pingg' of 'ping_mount'" in out.stderr, out.stderr


def test_cache_mode_prints_only_the_directory():
    """--cache writes under $ROS_HOME, keyed by the config, and prints the path only."""
    with tempfile.TemporaryDirectory() as ros_home:
        env = dict(os.environ, ROS_HOME=ros_home)
        out = subprocess.run([str(TOOL), '--config', str(DEFAULT_CONFIG), '--cache'],
                             capture_output=True, text=True, timeout=180, env=env)
        assert out.returncode == 0, out.stderr
        path = Path(out.stdout)
        assert path.is_dir() and (path / 'model.sdf').is_file()
        assert out.stdout == str(path), 'stdout must be the bare path (launch uses it)'
        assert path.parent == Path(ros_home) / 'blueboat_gazebo'
        # Same config, same directory: nothing piles up launch after launch.
        again = subprocess.run([str(TOOL), '--config', str(DEFAULT_CONFIG), '--cache'],
                               capture_output=True, text=True, timeout=180, env=env)
        assert again.stdout == out.stdout


def test_name_flows_to_every_artifact(tmp_path):
    """--name renames the instance everywhere at once: model, topics, bridge."""
    out = subprocess.run([str(TOOL), '--config', str(DEFAULT_CONFIG), '--name', 'boat_b',
                          '--out-dir', str(tmp_path / 'v')],
                         capture_output=True, text=True, timeout=180)
    assert out.returncode == 0, out.stderr
    out_dir = tmp_path / 'v'
    # The config that was used, with the name applied, sits next to the artifacts.
    used = yaml.safe_load((out_dir / 'vehicle.yaml').read_text())
    assert used['topic_namespace'] == 'boat_b'
    # The model is named after the instance...
    model = ET.parse(out_dir / 'model.sdf').getroot().find('model')
    assert model.get('name') == 'boat_b'
    assert ET.parse(out_dir / 'model.config').getroot().find('name').text == 'boat_b'
    # ...and so is every topic its plugins and sensors use.
    topics = [t.text for t in model.iter('topic')]
    assert topics and all(t.startswith('boat_b/') for t in topics), topics
    # The bridge agrees, so gz and ROS sides stay in sync.
    bridge = yaml.safe_load((out_dir / 'ros_gz_bridge.yaml').read_text())
    gz_topics = {e['gz_topic_name'] for e in bridge}
    assert any(t.startswith('/boat_b/prop_port/') for t in gz_topics), gz_topics
    assert not any(t.startswith('/blueboat/') for t in gz_topics), gz_topics


def test_name_gives_each_instance_its_own_cache_directory():
    """Two names from one config never share a directory; one name always does."""
    with tempfile.TemporaryDirectory() as ros_home:
        env = dict(os.environ, ROS_HOME=ros_home)

        def cache(*extra):
            out = subprocess.run([str(TOOL), '--config', str(DEFAULT_CONFIG), '--cache', *extra],
                                 capture_output=True, text=True, timeout=180, env=env)
            assert out.returncode == 0, out.stderr
            return out.stdout

        default = cache()
        a = cache('--name', 'boat_a')
        b = cache('--name', 'boat_b')
        assert len({default, a, b}) == 3
        assert cache('--name', 'boat_a') == a
        # Without --name the config's own namespace names the instance, as before.
        model = ET.parse(Path(default) / 'model.sdf').getroot().find('model')
        assert model.get('name') == 'blueboat'


def test_two_instances_from_one_config_share_no_topic(tmp_path):
    """
    Two names from one config, topic overrides included, share no topic.

    A relative override goes under the instance namespace on both sides, so
    a command for one instance never reaches the other; only the fixed
    /clock remains shared.
    """
    cfg = kit_config([{'slot': 'ping', 'of': 'ping_mount', 'type': 'ping_singlebeam',
                     'topic': 'sonar'}])
    config = tmp_path / 'custom.yaml'
    config.write_text(yaml.safe_dump(cfg, sort_keys=False))
    topics = {}
    for name in ('boat_a', 'boat_b'):
        out = subprocess.run([str(TOOL), '--config', str(config), '--name', name,
                              '--out-dir', str(tmp_path / name)],
                             capture_output=True, text=True, timeout=180)
        assert out.returncode == 0, out.stderr
        model = ET.parse(tmp_path / name / 'model.sdf').getroot()
        mine = {'/' + t.text.lstrip('/') for t in model.iter('topic')}
        for entry in yaml.safe_load((tmp_path / name / 'ros_gz_bridge.yaml').read_text()):
            mine |= {entry['gz_topic_name'], entry['ros_topic_name']}
        topics[name] = mine - {'/clock'}
    a, b = topics.values()
    assert a and b and not (a & b), a & b
    assert all(t.startswith('/boat_a/') for t in a), a


def test_rejects_a_name_that_is_not_a_ros_name(tmp_path):
    """A name that cannot be a topic prefix or a namespace is refused up front."""
    for bad in ('boat-b', '2boats', 'fleet/boat_b', ''):
        out = subprocess.run([str(TOOL), '--config', str(DEFAULT_CONFIG), '--name', bad,
                              '--out-dir', str(tmp_path / 'v')],
                             capture_output=True, text=True, timeout=180)
        assert out.returncode != 0, bad
        assert 'invalid instance name' in out.stderr, bad


def test_a_refused_config_writes_nothing(tmp_path):
    """The config is checked before anything is written: a refusal leaves no artifact."""
    cfg = kit_config([{'type': 'surveyor_multibeam', 'name': 'profiler', 'xyz': '0.35 0 -0.08',
                       'rpy': '0 0 0', 'sonar': {'rate': float('nan')}}])
    config = tmp_path / 'bad.yaml'
    config.write_text(yaml.safe_dump(cfg, sort_keys=False))
    out = subprocess.run([str(TOOL), '--config', str(config), '--out-dir', str(tmp_path / 'v')],
                         capture_output=True, text=True, timeout=180)
    assert out.returncode != 0 and 'rate' in out.stderr, out.stderr
    assert not (tmp_path / 'v').exists()
