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
"""Generation tests for the composed model: plugins, cross-refs, bridge accord."""

import importlib.util
from pathlib import Path
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET

from ament_index_python.packages import (get_package_prefix,
                                         get_package_share_directory)
from bluerobotics_parts import assembly
import pytest
import yaml

GZ_SHARE = Path(get_package_share_directory('blueboat_gazebo'))
DESC_SHARE = Path(get_package_share_directory('blueboat_description'))
PARTS_SHARE = Path(get_package_share_directory('bluerobotics_parts'))
MODEL_XACRO = GZ_SHARE / 'model.sdf.xacro'
URDF_XACRO = DESC_SHARE / 'urdf' / 'blueboat.urdf.xacro'
DEFAULT_CONFIG = (DESC_SHARE / 'config' / 'blueboat.yaml').read_text()

_SCRIPT = (Path(get_package_prefix('blueboat_gazebo'))
           / 'lib' / 'blueboat_gazebo' / 'generate_bridge_config.py')
_spec = importlib.util.spec_from_file_location('bridge_gen', _SCRIPT)
bridge_gen = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bridge_gen)


# The parts library is shared across vehicles; sweep only the BlueBoat's
# parts (the catalog wide check lives in bluerobotics_parts).
BLUEBOAT_PARTS = sorted({
    'basestation_antenna', 'blueboat_antenna_mast', 'blueboat_chassis',
    'blueboat_flag', 'blueboat_payload_bracket',
    'blueboat_ping_singlebeam_mount', 'm200_weedless_prop_ccw',
    'm200_weedless_prop_cw', 'omniscan_450_sidescan', 'ping_singlebeam',
    'surveyor_multibeam', 't200_prop_ccw', 't200_prop_cw', 't200_thruster'})


def catalog():
    """Part types the BlueBoat sweep covers."""
    return BLUEBOAT_PARTS


def kit_config(parts=(), extra=''):
    """
    Return the tests' own vehicle.

    The shipped hull and namespace, every slot filling with its default, plus
    parts. Independent of what the shipped config fits, so these tests follow
    the assembly rules rather than the current product.
    """
    cfg = yaml.safe_load(DEFAULT_CONFIG)
    cfg['slot_defaults'] = True
    cfg['parts'] = [dict(p) for p in parts]
    return yaml.safe_dump(cfg, sort_keys=False) + extra


KIT_CONFIG = kit_config()


# Types the chassis slots fit by default; everything else in the catalog is
# added explicitly below so FULL_CONFIG exercises the whole library.
DEFAULT_TYPES = {'blueboat_chassis', 'm200_weedless_prop_ccw', 'm200_weedless_prop_cw',
                 'blueboat_flag', 'blueboat_ping_singlebeam_mount', 'ping_singlebeam'}
SLOTTED_EXTRAS = {'blueboat_antenna_mast': 'mast', 'blueboat_payload_bracket': 'payload'}


def full_config_text(extra=''):
    """
    Build a config exercising every catalog type.

    Defaults fill the chassis slots; the mast and payload bracket go in their
    slots; every remaining type is free placed. test_full_config_covers_catalog
    enforces that nothing is left out.
    """
    parts = [{'slot': slot, 'type': t} for t, slot in SLOTTED_EXTRAS.items()]
    free = [t for t in catalog() if t not in DEFAULT_TYPES and t not in SLOTTED_EXTRAS]
    parts += [{'type': t, 'name': f'acc_{t}', 'xyz': f'{0.1 * i - 0.6:.2f} 0 0.5',
               'rpy': '0 0 0'} for i, t in enumerate(free)]
    return kit_config(parts, extra)


FULL_CONFIG = full_config_text()
NO_SENSOR_CONFIG = kit_config([{'slot': 'ping_mount', 'type': 'none'}])


def xacro(top_file, config_text, *extra_args):
    """Run xacro with a temp config; return the parsed XML root and text."""
    with tempfile.NamedTemporaryFile('w', suffix='.yaml', delete=False) as f:
        f.write(config_text)
        config_path = f.name
    out = subprocess.run(
        ['xacro', str(top_file), f'config_file:={config_path}', *extra_args],
        check=True, capture_output=True, text=True, timeout=120)
    return ET.fromstring(out.stdout), out.stdout


def urdf_instances(config_text):
    """(type, name) pairs of the assembled URDF for a config."""
    root, _ = xacro(URDF_XACRO, config_text)
    return [(e.get('type'), e.get('name')) for e in root.findall('assembly_part')]


def plugins(root, filename):
    """Return the plugin elements with the given filename attribute."""
    return [p for p in root.iter('plugin') if p.get('filename') == filename]


# The sensors the boat always carries (bluerobotics_parts' gz_onboard_sensors.xacro).
ONBOARD = {'imu', 'magnetometer', 'gps'}


def test_model_generation_follows_config():
    """Plugin and sensor counts track the config; no xacro residue."""
    root, text = xacro(MODEL_XACRO, FULL_CONFIG)
    assert 'xacro:' not in text and 'xmlns:xacro' not in text
    assert 'assembly_part' not in text and 'assembly_slot' not in text, \
        'manifest elements belong to the URDF only'
    # One Thruster per propeller instance: the two defaults plus the free
    # placed T200 props of the full config.
    props = [n for t, n in urdf_instances(FULL_CONFIG) if t.endswith(('_prop_ccw', '_prop_cw'))]
    assert len(props) == 4
    assert {t.find('joint_name').text for t in plugins(root, 'gz-maritime-thruster-system')} == \
        {f'{n}_joint' for n in props}
    assert len(plugins(root, 'gz-maritime-hydrodynamics-system')) == 1
    assert not plugins(root, 'gz-sim-hydrodynamics-system')
    assert {s.get('name') for s in root.iter('sensor')} >= ONBOARD
    sensors = [s for s in root.iter('sensor') if s.get('name') not in ONBOARD]
    assert {s.get('type') for s in sensors} == {'gpu_lidar', 'custom'}
    # The Ping2's lidar, and gz_sonar's sensors: one per sidescan side and
    # the profiler.
    assert len([s for s in sensors if s.get('type') == 'gpu_lidar']) == 1
    sonar_types = sorted(s.get('{http://gazebosim.org/schema}type') or s.get('gz:type')
                         for s in sensors if s.get('type') == 'custom')
    assert sonar_types == ['profiling_sonar', 'sidescan_sonar', 'sidescan_sonar']
    empty_root, _ = xacro(MODEL_XACRO, NO_SENSOR_CONFIG)
    assert {s.get('name') for s in empty_root.iter('sensor')} == ONBOARD, \
        'emptying the Ping slot removes the sensor'
    assert len(plugins(empty_root, 'gz-maritime-thruster-system')) == 2


def test_the_onboard_sensors_sit_on_links_of_their_own_name():
    """On <name>_onboard, clear of a part a config names gps or navigator."""
    root, _ = xacro(MODEL_XACRO, FULL_CONFIG)
    holders = {sensor.get('name'): link.get('name') for link in root.iter('link')
               for sensor in link.findall('sensor') if sensor.get('name') in ONBOARD}
    assert holders == {'imu': 'navigator_onboard', 'magnetometer': 'navigator_onboard',
                       'gps': 'gps_onboard'}
    # The IMU's orientation is against the world, not the spawn pose.
    imu = next(s for s in root.iter('sensor') if s.get('name') == 'imu')
    assert imu.findtext('imu/orientation_reference_frame/localization') == 'ENU'


def test_the_worlds_run_what_the_onboard_sensors_need():
    """The IMU, compass and GPS systems, and where the world is."""
    for world in ('blueboat_water.sdf', 'blueboat_playground.sdf', 'blueboat_waves.sdf'):
        w = ET.parse(GZ_SHARE / 'worlds' / world).getroot().find('world')
        loaded = {p.get('filename') for p in w.findall('plugin')}
        needed = {'gz-sim-imu-system', 'gz-sim-magnetometer-system', 'gz-sim-navsat-system'}
        assert needed <= loaded, f'{world}: {needed - loaded}'
        assert w.find('spherical_coordinates/latitude_deg') is not None, world


def test_thrusters_follow_the_propeller_parts():
    """One Thruster per propeller instance, on its joint, with the part's drive data."""
    root, _ = xacro(MODEL_XACRO, KIT_CONFIG)
    thrusters = {t.find('joint_name').text: t
                 for t in plugins(root, 'gz-maritime-thruster-system')}
    assert set(thrusters) == {'prop_port_joint', 'prop_stbd_joint'}
    port, stbd = thrusters['prop_port_joint'], thrusters['prop_stbd_joint']
    # Counter rotating pair: opposite coefficient signs; same limits.
    assert float(port.find('thrust_coefficient').text) == \
        -float(stbd.find('thrust_coefficient').text)
    assert float(port.find('max_thrust_cmd').text) > 0 > float(port.find('min_thrust_cmd').text)
    assert port.find('topic').text == 'blueboat/prop_port/cmd'
    # Empty a motor slot and rename the other: the plugins follow.
    cfg = kit_config([
        {'slot': 'prop_port', 'type': 'none'},
        {'slot': 'prop_stbd', 'type': 't200_prop_cw', 'name': 'right', 'topic': 'r'}])
    root, _ = xacro(MODEL_XACRO, cfg)
    thrusters = plugins(root, 'gz-maritime-thruster-system')
    assert [t.find('joint_name').text for t in thrusters] == ['right_joint']
    assert thrusters[0].find('topic').text == 'blueboat/r/cmd'


def test_sensors_follow_their_part_frame():
    """A sensor link is posed at the part's declared sensing frame."""
    root, _ = xacro(MODEL_XACRO, KIT_CONFIG)
    sensor_links = [li for li in root.iter('link') if li.get('name') == 'ping_sensor']
    assert len(sensor_links) == 1
    assert sensor_links[0].find('pose').get('relative_to') == 'ping_beam'
    sensor = sensor_links[0].find('sensor')
    assert sensor.find('frame_id').text == 'blueboat/ping_beam'


HULL = yaml.safe_load(DEFAULT_CONFIG)['hull_displacement']
WATER_DENSITY = 1025.0


def pontoon_boxes(model_root):
    """Return [(name, x, y, z, lx, ly, lz)] of the hull_displacement link's boxes."""
    return link_boxes(model_root, 'hull_displacement')


def windage_boxes(model_root):
    """Return [(name, x, y, z, lx, ly, lz)] of the windage link's boxes."""
    return link_boxes(model_root, 'windage')


def link_boxes(model_root, link_name):
    """Return [(name, x, y, z, lx, ly, lz)] of every box collision of a link."""
    link = next(li for li in model_root.iter('link') if li.get('name') == link_name)
    boxes = []
    for coll in link.findall('collision'):
        x, y, z = (float(v) for v in coll.find('pose').text.split()[:3])
        lx, ly, lz = (float(v) for v in coll.find('geometry/box/size').text.split())
        boxes.append((coll.get('name'), x, y, z, lx, ly, lz))
    return boxes


def test_hull_displacement_is_its_own_enabled_link():
    """
    Displacement lives on a dedicated link the worlds enable by name.

    Fixed to base_link; the parts' collisions never displace. The stock
    buoyancy system floats every collision of the link it is enabled on, so
    nothing but a buoyancy box may live here.
    """
    root, _ = xacro(MODEL_XACRO, DEFAULT_CONFIG)
    link = next(li for li in root.iter('link') if li.get('name') == 'hull_displacement')
    assert link.find('pose').get('relative_to') == 'base_link'
    joint = next(j for j in root.iter('joint') if j.get('name') == 'hull_displacement_joint')
    assert joint.get('type') == 'fixed'
    assert joint.find('parent').text == 'base_link'
    assert joint.find('child').text == 'hull_displacement'
    for coll in link.findall('collision'):
        assert coll.get('{http://gazebosim.org/schema}buoyancy') == 'true', (
            f'{coll.get("name")}: an unmarked box on the enabled link would displace water')
    for world in ('blueboat_water.sdf', 'blueboat_playground.sdf'):
        text = (GZ_SHARE / 'worlds' / world).read_text()
        assert '<enable>blueboat::hull_displacement</enable>' in text, world
        assert '<enable>blueboat</enable>' not in text, f'{world}: must not enable the whole model'


def test_pontoons_are_buoyancy_only_geometry():
    """
    Every pontoon carries gz:buoyancy="true" and collides with nothing.

    A world whose buoyancy reads marked collisions (gz-maritime's) then
    floats the boat under any spawn name with no <enable> list; the stock
    system ignores the attribute, so the worlds here still enable the link.
    The zero collide_bitmask keeps the boxes out of contact, which stays
    with the chassis collisions they overlap.
    """
    root, _ = xacro(MODEL_XACRO, DEFAULT_CONFIG)
    pontoons = [name for name, *_ in pontoon_boxes(root)]
    marked = [c.get('name') for c in root.iter('collision')
              if c.get('{http://gazebosim.org/schema}buoyancy') == 'true']
    assert sorted(marked) == sorted(pontoons)
    for coll in root.iter('collision'):
        if coll.get('name') not in pontoons:
            continue
        bitmask = coll.find('surface/contact/collide_bitmask')
        assert bitmask is not None, f'{coll.get("name")}: must not collide'
        assert int(bitmask.text, 16) == 0, coll.get('name')


def test_one_windage_box_per_hull_on_its_own_link():
    """
    Each hull has one box marked gz:wind="true", spanning the whole pontoon.

    A world with gz-maritime's wind system pushes on the part above the
    waterline, whatever name the boat was spawned under. One box per hull,
    not the buoyancy segments, so a head wind sees each hull's frontal area
    once. The boxes sit on a link of their own, fixed to base_link like
    hull_displacement, because the stock buoyancy system floats every
    collision of the link it is enabled on: on hull_displacement they would
    double the displacement. They collide with nothing and carry no
    gz:buoyancy mark, so they displace nothing in either system.
    """
    root, _ = xacro(MODEL_XACRO, DEFAULT_CONFIG)
    boxes = windage_boxes(root)
    marked = [c.get('name') for c in root.iter('collision')
              if c.get('{http://gazebosim.org/schema}wind') == 'true']
    assert sorted(marked) == ['windage_port', 'windage_stbd']
    assert sorted(name for name, *_ in boxes) == sorted(marked)
    for name, x, y, z, lx, ly, lz in boxes:
        sign = +1 if name.endswith('port') else -1
        assert (x, y, z) == pytest.approx((HULL['x'], sign * HULL['y'], HULL['z']))
        assert (lx, ly, lz) == pytest.approx((HULL['length'], HULL['width'], HULL['height']))
    for coll in root.iter('collision'):
        if coll.get('name') not in marked:
            continue
        assert coll.get('{http://gazebosim.org/schema}buoyancy') is None, coll.get('name')
        bitmask = coll.find('surface/contact/collide_bitmask')
        assert bitmask is not None and int(bitmask.text, 16) == 0, coll.get('name')
    link = next(li for li in root.iter('link') if li.get('name') == 'windage')
    assert link.find('pose').get('relative_to') == 'base_link'
    joint = next(j for j in root.iter('joint') if j.get('name') == 'windage_joint')
    assert joint.get('type') == 'fixed'
    assert joint.find('parent').text == 'base_link'
    assert joint.find('child').text == 'windage'
    hull = next(li for li in root.iter('link') if li.get('name') == 'hull_displacement')
    assert not [c for c in hull.findall('collision') if c.get('name') in marked], (
        'a windage box on hull_displacement displaces water under the stock buoyancy')
    for world in (GZ_SHARE / 'worlds').glob('*.sdf'):
        enabled = re.findall(r'<enable>(.*?)</enable>', world.read_text())
        assert not [e for e in enabled if 'windage' in e], f'{world.name} floats the windage link'


def test_the_boat_leaves_a_wake_from_its_pontoons():
    """
    gz-maritime's wake plugin, one hull per pontoon at the waterline.

    As long and as wide as the hull_displacement boxes, at their x and either
    y, with no draft: the hulls' hollows hold the boat's weight. A config
    without hull_displacement has no pontoons and leaves no wake.
    """
    root, _ = xacro(MODEL_XACRO, DEFAULT_CONFIG)
    wakes = plugins(root, 'gz-maritime-wake-system')
    assert len(wakes) == 1
    assert wakes[0].get('name') == 'gz::sim::maritime::Wake'
    hulls = wakes[0].findall('hull')
    assert len(hulls) == 2
    ys = []
    for h in hulls:
        x, y, z, *_ = (float(v) for v in h.find('pose').text.split())
        assert (x, z) == pytest.approx((HULL['x'], 0.0))
        ys.append(y)
        assert float(h.find('length').text) == pytest.approx(HULL['length'])
        assert float(h.find('beam').text) == pytest.approx(HULL['width'])
        assert h.find('draft') is None, 'a draft overrides the weight'
    assert sorted(ys) == pytest.approx([-HULL['y'], HULL['y']])

    cfg = yaml.safe_load(DEFAULT_CONFIG)
    del cfg['hull_displacement']
    bare, _ = xacro(MODEL_XACRO, yaml.safe_dump(cfg))
    assert not plugins(bare, 'gz-maritime-wake-system')


def test_the_waves_world_feels_the_wakes():
    """The waves world runs the wake system with the wave buoyancy."""
    world = ET.parse(GZ_SHARE / 'worlds' / 'blueboat_waves.sdf').getroot()
    loaded = {(p.get('filename'), p.get('name')) for p in world.iter('plugin')}
    assert ('gz-maritime-wake-system', 'gz::sim::maritime::WakeWaves') in loaded
    assert ('gz-maritime-wave-buoyancy-system',
            'gz::sim::maritime::WaveBuoyancy') in loaded


def test_pontoons_tile_and_float_the_boat():
    """Segmented pontoons mirror across y, tile, and give positive reserve buoyancy."""
    root, _ = xacro(MODEL_XACRO, DEFAULT_CONFIG)
    boxes = pontoon_boxes(root)
    assert len(boxes) == 2 * HULL['segments']
    sides = {}
    for name, x, y, z, lx, ly, lz in boxes:
        sides.setdefault(name.split('_')[1], []).append((x, y, z, lx, ly, lz))
    assert set(sides) == {'port', 'stbd'}
    seg_len = HULL['length'] / HULL['segments']
    for side, sign in (('port', +1), ('stbd', -1)):
        segments = sorted(sides[side])
        for x, y, z, lx, ly, lz in segments:
            assert y == pytest.approx(sign * HULL['y']) and z == pytest.approx(HULL['z'])
            assert (lx, ly, lz) == pytest.approx((seg_len, HULL['width'], HULL['height']))
        for (x0, *_), (x1, *_) in zip(segments, segments[1:]):
            assert x1 - x0 == pytest.approx(seg_len), f'{side}: gap or overlap'
    urdf_root = ET.parse(DESC_SHARE / 'urdf' / 'blueboat.urdf').getroot()
    mass = sum(float(m.get('value')) for m in urdf_root.findall('.//inertial/mass'))
    volume = sum(lx * ly * lz for *_, lx, ly, lz in boxes)
    assert WATER_DENSITY * volume > mass, 'boat would sink fully loaded'
    draft = mass / (WATER_DENSITY * 2 * HULL['length'] * HULL['width'])
    assert draft < HULL['height'], 'waterline above the pontoon tops'


def test_installed_model_merges_the_gazebo_flavoured_urdf():
    """
    The model merges the Gazebo flavoured URDF installed next to it.

    model://blueboat/blueboat.urdf is the gltf_up:=z expansion: glTF visuals
    pre-rotated for Gazebo, same parts as the ROS URDF.
    """
    model_dir = GZ_SHARE / 'models' / 'blueboat'
    root = ET.parse(model_dir / 'model.sdf').getroot()
    assert next(root.iter('include')).find('uri').text == 'model://blueboat/blueboat.urdf'
    gz_urdf = ET.parse(model_dir / 'blueboat.urdf').getroot()
    ros_urdf = ET.parse(DESC_SHARE / 'urdf' / 'blueboat.urdf').getroot()
    assert {li.get('name') for li in gz_urdf.findall('link')} == \
        {li.get('name') for li in ros_urdf.findall('link')}
    gz_rpys = {v.find('origin').get('rpy') for v in gz_urdf.iter('visual')
               if v.find('geometry/mesh') is not None}
    ros_rpys = {v.find('origin').get('rpy') for v in ros_urdf.iter('visual')
                if v.find('geometry/mesh') is not None}
    # legacy exports, and profile axes deliveries (axes="gltf" in part_visual)
    assert gz_rpys <= {'1.5708 0 0', '1.5708 0 1.5708'}
    assert ros_rpys <= {'0 0 0', '0 0 1.5708'}


def test_installed_model_sdf_carries_the_specs_comment():
    """The stamped model.sdf repeats the URDF specs; the masses agree."""
    text = (GZ_SHARE / 'models' / 'blueboat' / 'model.sdf').read_text()
    assert 'model specs' in text, 'installed model.sdf is not stamped'
    match = re.search(r'^  total mass: +([\d.]+) kg', text, re.M)
    assert match, 'specs comment misses the total mass row'
    urdf_root = ET.parse(DESC_SHARE / 'urdf' / 'blueboat.urdf').getroot()
    total = sum(float(m.get('value'))
                for m in urdf_root.findall('.//inertial/mass'))
    assert float(match.group(1)) == pytest.approx(total, abs=5e-4)


def test_plugin_references_survive_lumping():
    """
    #8: plugin joint/link refs exist in the POST-lumping converted model.

    gz's URDF conversion lumps fixed joints away, so references must be
    validated against the converted model, not the raw URDF.
    """
    sdf_root, _ = xacro(MODEL_XACRO, FULL_CONFIG)
    urdf_root, urdf_text = xacro(URDF_XACRO, FULL_CONFIG)
    joint_refs = {ref.text for ref in sdf_root.iter('joint_name')}
    link_refs = {ref.text for ref in sdf_root.iter('link_name')}
    urdf_joints = {j.get('name') for j in urdf_root.findall('joint')}
    urdf_links = {li.get('name') for li in urdf_root.findall('link')}
    assert joint_refs <= urdf_joints
    assert link_refs <= urdf_links
    with tempfile.NamedTemporaryFile('w', suffix='.urdf', delete=False) as f:
        f.write(urdf_text)
        urdf_path = f.name
    out = subprocess.run(['gz', 'sdf', '-p', urdf_path], check=True,
                         capture_output=True, text=True, timeout=60)
    converted = ET.fromstring(out.stdout)
    surviving_joints = {j.get('name') for j in converted.iter('joint')}
    surviving_links = {li.get('name') for li in converted.iter('link')}
    surviving_frames = {fr.get('name') for fr in converted.iter('frame')}
    assert joint_refs <= surviving_joints, (
        f'plugin joints lumped away: {joint_refs - surviving_joints}')
    assert link_refs <= surviving_links, (
        f'plugin links lumped away: {link_refs - surviving_links}')
    sensor_frames = {li.find('pose').get('relative_to')
                     for li in sdf_root.iter('link') if li.find('pose') is not None
                     and li.find('pose').get('relative_to')}
    assert sensor_frames <= surviving_frames | surviving_links, (
        f'sensor frames not in the converted model: '
        f'{sensor_frames - surviving_frames - surviving_links}')


def sdf_gz_topics(root):
    """Collect the gz-side topics the model's sensors and Thruster plugins declare."""
    topics = {sensor.find('topic').text for sensor in root.iter('sensor')}
    topics |= {t.find('topic').text for t in plugins(root, 'gz-maritime-thruster-system')}
    return {t if t.startswith('/') else '/' + t for t in topics}


def test_sensor_and_bridge_topics_agree():
    """
    Model gz topics equal generated bridge gz topics, by construction.

    Fixed entries (clock, joint states) and extra_bridge_topics pass through
    untouched; everything else must match a topic the model gives a sensor
    or a Thruster plugin.
    """
    extra = {
        'ros_topic_name': '/diagnostics', 'gz_topic_name': '/diagnostics',
        'ros_type_name': 'std_msgs/msg/Empty', 'gz_type_name': 'gz.msgs.Empty',
        'direction': 'GZ_TO_ROS'}
    renamed = kit_config([
        {'slot': 'ping', 'of': 'ping_mount', 'type': 'ping_singlebeam',
         'name': 'sonar', 'topic': 'echo'}])
    for config in (FULL_CONFIG, DEFAULT_CONFIG, KIT_CONFIG, NO_SENSOR_CONFIG, renamed,
                   full_config_text('topic_namespace: boat_a\n')):
        cfg = yaml.safe_load(config)
        cfg.setdefault('extra_bridge_topics', []).append(extra)
        entries = bridge_gen.bridge_entries(cfg, urdf_instances(config))
        assert extra in entries, 'extra_bridge_topics dropped'
        ns = cfg.get('topic_namespace', 'blueboat')
        fixed = {'/clock', f'/{ns}/joint_states', extra['gz_topic_name']}
        bridge_topics = {e['gz_topic_name'] for e in entries
                         if e['gz_topic_name'] not in fixed}
        # Sonars go through kai_sonar_bridge, not ros_gz_bridge.
        sonar = bridge_gen.sonar_entries(cfg, urdf_instances(config))
        bridge_topics |= set(sonar['/**']['ros__parameters'].get('gz_topics', []))
        root, _ = xacro(MODEL_XACRO, config)
        assert sdf_gz_topics(root) == bridge_topics


def test_full_config_covers_catalog():
    """FULL_CONFIG (with the defaults) fits every part type the library offers."""
    types = {t for t, _ in urdf_instances(FULL_CONFIG)}
    assert types == set(catalog()), (
        f'FULL_CONFIG drift: missing {set(catalog()) - types}, '
        f'unknown {types - set(catalog())}')


def test_sensor_frame_ids_resolve_in_tf():
    """
    Every sensor's <frame_id> names a frame TF actually carries.

    TF comes from the URDF via robot_state_publisher, which prefixes every
    frame with the instance name; gz's derived SDF scoped ids and the
    ${name}_sensor wrapper links are in neither, so an unset frame_id
    yields messages no lookup_transform can resolve.
    """
    config = full_config_text('topic_namespace: boat_a\n')
    sdf_root, _ = xacro(MODEL_XACRO, config)
    urdf_root, _ = xacro(URDF_XACRO, config)
    urdf_links = {li.get('name') for li in urdf_root.findall('link')}
    sensors = list(sdf_root.iter('sensor'))
    assert sensors
    for sensor in sensors:
        frame = sensor.find('frame_id')
        assert frame is not None, (
            f'sensor {sensor.get("name")} sets no <frame_id>')
        prefix, _, link = frame.text.partition('/')
        assert prefix == 'boat_a' and link in urdf_links, (
            f'sensor {sensor.get("name")} publishes frame_id {frame.text!r}, '
            f'which robot_state_publisher never puts in TF for instance boat_a')
    # The sonars reach ROS through kai_sonar_bridge, stamped with the frames
    # it is given, not the sensors' <frame_id>.
    params = bridge_gen.sonar_entries(yaml.safe_load(config), urdf_instances(config))[
        '/**']['ros__parameters']
    assert params['frame_ids']
    for frame in params['frame_ids']:
        prefix, _, link = frame.partition('/')
        assert prefix == 'boat_a' and link in urdf_links, (
            f'kai_sonar_bridge stamps {frame!r}, which TF does not carry')


@pytest.mark.parametrize('config', sorted(
    p.name for p in (DESC_SHARE / 'config').glob('blueboat*.yaml')))
def test_every_shipped_config_generates(config):
    """
    Each shipped config generates a model whose topics the bridges cover.

    A variant (blueboat_sonar.yaml, say) differs from the default only in
    its parts; anything else drifting would make it a different vehicle.
    """
    text = (DESC_SHARE / 'config' / config).read_text()
    cfg, default = yaml.safe_load(text), yaml.safe_load(DEFAULT_CONFIG)
    for key in set(cfg) | set(default):
        if key not in ('parts', 'base', 'slot_defaults'):
            assert cfg.get(key) == default.get(key), f'{config}: {key} differs from blueboat.yaml'
    ns = cfg.get('topic_namespace', 'blueboat')
    entries = bridge_gen.bridge_entries(cfg, urdf_instances(text))
    fixed = {'/clock', f'/{ns}/joint_states'}
    bridge_topics = {e['gz_topic_name'] for e in entries if e['gz_topic_name'] not in fixed}
    sonar = bridge_gen.sonar_entries(cfg, urdf_instances(text))
    bridge_topics |= set(sonar['/**']['ros__parameters'].get('gz_topics', []))
    root, _ = xacro(MODEL_XACRO, text)
    assert sdf_gz_topics(root) == bridge_topics


def test_installed_artifacts_match_shipped_config():
    """The generated files that ship agree with the config they came from."""
    cfg = yaml.safe_load(DEFAULT_CONFIG)
    installed_urdf = DESC_SHARE / 'urdf' / 'blueboat.urdf'
    bridge_yaml = GZ_SHARE / 'config' / 'ros_gz_bridge.yaml'
    assert yaml.safe_load(bridge_yaml.read_text()) == \
        bridge_gen.bridge_entries(cfg, [(t, n) for t, n, _ in assembly.instances(
            ET.parse(installed_urdf).getroot())])
    urdf = ET.parse(installed_urdf).getroot()
    links = {li.get('name') for li in urdf.findall('link')}
    for part in urdf.findall('assembly_part'):
        assert part.get('name') in links, f'{part.get("name")} missing from shipped URDF'


def test_model_name_follows_the_topic_namespace():
    """The composed model is named after the config's topic_namespace."""
    root, _ = xacro(MODEL_XACRO, DEFAULT_CONFIG.replace(
        'topic_namespace: blueboat', 'topic_namespace: boat_a'))
    assert root.find('model').get('name') == 'boat_a'


def test_ardupilot_channels_command_the_thrusters_topics():
    """
    The SITL variant's servo channels command exactly what the Thrusters hear.

    A motor's topic override, relative or absolute, reaches the Thruster and
    the ArduPilot control block alike; otherwise ArduRover would command a
    topic nobody listens on.
    """
    cfg = kit_config([
        {'slot': 'prop_stbd', 'type': 't200_prop_cw', 'gz_topic': '/fleet/stbd'},
        {'slot': 'prop_port', 'type': 't200_prop_ccw', 'topic': 'left'}])
    root, _ = xacro(MODEL_XACRO, cfg, 'ardupilot:=true')
    thrusters = {t.find('joint_name').text: t.find('topic').text
                 for t in plugins(root, 'gz-maritime-thruster-system')}
    controls = {c.find('jointName').text: c.find('cmd_topic').text
                for c in root.iter('control')}
    assert controls == {'prop_stbd_joint': '/fleet/stbd/cmd',
                        'prop_port_joint': '/blueboat/left/cmd'}
    for joint, topic in controls.items():
        assert topic == '/' + thrusters[joint].lstrip('/')
