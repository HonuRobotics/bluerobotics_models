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
The assembly module on URDFs small enough to work out by hand.

Two things live in bluerobotics_parts.assembly: the poses and the mass of an
assembled URDF, and the check of a vehicle config against the manifest the
assembly leaves in it. Both are tested here on a three link arm whose
numbers are plain, so a wrong sign or a wrong order of rotations shows.
"""

import math
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET

from ament_index_python.packages import get_package_prefix
from bluerobotics_parts import assembly
import pytest
import yaml

SCRIPT = (Path(get_package_prefix('bluerobotics_parts'))
          / 'lib' / 'bluerobotics_parts' / 'check_assembly.py')

# base, an arm one metre ahead of it and turned a quarter turn to the left,
# and a tip one metre along the arm: so the tip is at (1, 1, 0) of the base.
# The mast hangs from a joint with no origin, and carries no mass.
ARM = """
<robot name="arm">
  <link name="base_link">
    <inertial><mass value="2"/></inertial>
  </link>
  <link name="arm"/>
  <link name="tip">
    <inertial><origin xyz="0 0 1"/><mass value="1"/></inertial>
  </link>
  <link name="mast"/>
  <joint name="arm_joint" type="fixed">
    <parent link="base_link"/><child link="arm"/>
    <origin xyz="1 0 0" rpy="0 0 1.5707963267948966"/>
  </joint>
  <joint name="tip_joint" type="fixed">
    <parent link="arm"/><child link="tip"/>
    <origin xyz="1 0 0"/>
  </joint>
  <joint name="mast_joint" type="fixed">
    <parent link="arm"/><child link="mast"/>
  </joint>
</robot>
"""

# What assembly.xacro leaves in a URDF: a hull with an echosounder in its slot
# and one more slot, left empty.
MANIFEST = """
<robot name="boat">
  <assembly_part type="blueboat_chassis" name="base_link" parent=""/>
  <assembly_part type="ping_singlebeam" name="ping" parent="base_link"/>
  <assembly_slot of="base_link" name="ping"/>
  <assembly_slot of="base_link" name="payload"/>
  <assembly_slot of="ping" name="head"/>
</robot>
"""


def manifest(extra=''):
    """Return the manifest's root, with more elements in it when given."""
    return ET.fromstring(MANIFEST.replace('</robot>', extra + '</robot>'))


def matching_config():
    """Return a config the manifest satisfies."""
    return {
        'topic_namespace': 'blueboat',
        'base': {'type': 'blueboat_chassis', 'name': 'base_link'},
        'parts': [{'slot': 'ping', 'type': 'ping_singlebeam'}],
    }


def test_rotations_follow_the_urdf_convention():
    """Roll, pitch and yaw turn about the fixed x, y and z axes, yaw last."""
    quarter = math.pi / 2
    identity = (assembly.rpy_matrix(0, 0, 0), (0.0, 0.0, 0.0))
    assert assembly.apply(identity, (1, 2, 3)) == pytest.approx((1, 2, 3))

    def turned(r, p, y, v):
        return assembly.apply((assembly.rpy_matrix(r, p, y), (0.0, 0.0, 0.0)), v)

    # A quarter turn of yaw takes x to y, of pitch x to -z, of roll y to z.
    assert turned(0, 0, quarter, (1, 0, 0)) == pytest.approx((0, 1, 0), abs=1e-12)
    assert turned(0, quarter, 0, (1, 0, 0)) == pytest.approx((0, 0, -1), abs=1e-12)
    assert turned(quarter, 0, 0, (0, 1, 0)) == pytest.approx((0, 0, 1), abs=1e-12)
    # A turn, not a mirror: each also takes the axis it arrives at on to the
    # reverse of the one it left (for pitch -z to -x, which is z to x).
    assert turned(0, 0, quarter, (0, 1, 0)) == pytest.approx((-1, 0, 0), abs=1e-12)
    assert turned(0, quarter, 0, (0, 0, 1)) == pytest.approx((1, 0, 0), abs=1e-12)
    assert turned(quarter, 0, 0, (0, 0, 1)) == pytest.approx((0, -1, 0), abs=1e-12)
    # Roll first, yaw last: y goes to z with the roll, and the yaw leaves z alone.
    assert turned(quarter, 0, quarter, (0, 1, 0)) == pytest.approx((0, 0, 1), abs=1e-12)
    # Roll then pitch: y to z, z to x. Roll then yaw: z to -y, -y to x.
    assert turned(quarter, quarter, 0, (0, 1, 0)) == pytest.approx((1, 0, 0), abs=1e-12)
    assert turned(quarter, 0, quarter, (0, 0, 1)) == pytest.approx((1, 0, 0), abs=1e-12)


def test_the_second_transform_is_given_in_the_frame_of_the_first():
    """A metre ahead after a quarter turn to the left is a metre to the left."""
    first = (assembly.rpy_matrix(0, 0, math.pi / 2), (1.0, 0.0, 0.0))
    second = (assembly.rpy_matrix(0, 0, 0), (1.0, 0.0, 0.0))
    assert assembly.apply(assembly.compose(first, second), (0, 0, 0)) == \
        pytest.approx((1, 1, 0), abs=1e-12)
    # The order matters: the other way round the turn comes after both steps.
    assert assembly.apply(assembly.compose(second, first), (0, 0, 0)) == \
        pytest.approx((2, 0, 0), abs=1e-12)


def test_an_origin_gives_its_transform_and_none_gives_the_identity():
    """An <origin> may be missing, as may the element that would hold it."""
    joint = ET.fromstring('<joint><origin xyz="1 2 3" rpy="0 0 3.141592653589793"/></joint>')
    assert assembly.apply(assembly.origin_tf(joint), (1, 0, 0)) == \
        pytest.approx((0, 2, 3), abs=1e-12)
    # xyz alone, rpy alone: the one left out is zero.
    only_rpy = ET.fromstring('<joint><origin rpy="0 0 1.5707963267948966"/></joint>')
    assert assembly.apply(assembly.origin_tf(only_rpy), (1, 0, 0)) == \
        pytest.approx((0, 1, 0), abs=1e-12)
    for nothing in (ET.fromstring('<joint/>'), None):
        assert assembly.apply(assembly.origin_tf(nothing), (1, 2, 3)) == pytest.approx((1, 2, 3))


def test_link_poses_follow_the_joint_tree():
    """Every link is placed in the root link's frame, through its parents."""
    poses = assembly.link_poses(ET.fromstring(ARM))
    assert set(poses) == {'base_link', 'arm', 'tip', 'mast'}

    def at(link):
        return assembly.apply(poses[link], (0, 0, 0))

    assert at('base_link') == pytest.approx((0, 0, 0))
    assert at('arm') == pytest.approx((1, 0, 0), abs=1e-12)
    assert at('tip') == pytest.approx((1, 1, 0), abs=1e-12)
    # A joint with no origin leaves the child on its parent.
    assert at('mast') == pytest.approx(at('arm'), abs=1e-12)
    # The tip is turned as the arm is: its x axis points along the base's y.
    assert assembly.apply(poses['tip'], (1, 0, 0)) == pytest.approx((1, 2, 0), abs=1e-12)


def test_the_mass_is_weighed_where_each_inertial_sits():
    """The total mass, and its centre in the root link's frame."""
    total, centre = assembly.mass_properties(ET.fromstring(ARM))
    # 2 kg at the base's origin and 1 kg a metre above the tip, at (1, 1, 1);
    # the arm and the mast have no inertial and weigh nothing.
    assert total == pytest.approx(3)
    assert centre == pytest.approx((1 / 3, 1 / 3, 1 / 3), abs=1e-12)


def test_the_manifest_lists_the_instances_and_the_slots():
    """Instances come in the order they were assembled; slots as a set."""
    root = manifest()
    assert assembly.instances(root) == [
        ('blueboat_chassis', 'base_link', ''), ('ping_singlebeam', 'ping', 'base_link')]
    assert assembly.slots(root) == {
        ('base_link', 'ping'), ('base_link', 'payload'), ('ping', 'head')}


def test_the_root_link_is_base_link_unless_the_config_names_it():
    """The base may be missing, empty, or without a name."""
    for cfg in ({}, {'base': None}, {'base': {'type': 'blueboat_chassis'}}):
        assert assembly.base_name(cfg) == 'base_link'
    assert assembly.base_name({'base': {'name': 'frame'}}) == 'frame'


def test_a_config_the_assembly_satisfies_has_no_problems():
    """Slot entries, an entry on another instance, a free entry and none at all."""
    cfg = matching_config()
    assert assembly.problems(cfg, manifest()) == []
    assembly.check(cfg, manifest())
    # A slot of a part that is not the base is addressed with `of`.
    cfg['parts'].append({'slot': 'head', 'of': 'ping', 'type': 'none'})
    # A free entry that was assembled, and one of type none, which never is.
    cfg['parts'] += [{'name': 'beacon', 'type': 'beacon', 'parent': 'base_link'},
                     {'name': 'gone', 'type': 'none'}]
    cfg['slots'] = [{'of': 'ping', 'name': 'top', 'xyz': '0 0 0.1'}]
    root = manifest('<assembly_part type="beacon" name="beacon" parent="base_link"/>'
                    '<assembly_slot of="ping" name="top"/>')
    assert assembly.problems(cfg, root) == []
    # Nothing at all is asked of an empty config.
    assert assembly.problems({}, manifest()) == []


@pytest.mark.parametrize('change, said', [
    # A key nobody reads, at each level.
    (lambda c: c.update(topic_namspace='x'), "the config has unknown key(s) ['topic_namspace']"),
    (lambda c: c['base'].update(colour='red'), "base has unknown key(s) ['colour']"),
    (lambda c: c['parts'][0].update(pose='0 0 0'),
     "slot entry 'ping' of 'base_link' has unknown key(s) ['pose']"),
    (lambda c: c['parts'].append({'name': 'ping', 'type': 'ping_singlebeam', 'slot_of': 'x'}),
     "free entry 'ping' has unknown key(s) ['slot_of']"),
    (lambda c: c.update(slots=[{'of': 'base_link', 'name': 'payload', 'size': 1}]),
     "ad hoc slot 'payload' of 'base_link' has unknown key(s) ['size']"),
    # A slot the instance does not have: its own slots are listed.
    (lambda c: c['parts'].append({'slot': 'camera', 'type': 'ping360'}),
     "slot entry 'camera' of 'base_link' matches nothing: "
     "'base_link' has slots ['payload', 'ping']"),
    # A slot of an instance that does not exist: the instances are listed.
    (lambda c: c['parts'].append({'slot': 'head', 'of': 'mast', 'type': 'none'}),
     "slot entry 'head' of 'mast' matches nothing: "
     "no instance named 'mast' (instances: ['base_link', 'ping'])"),
    # A free entry that the assembly did not build.
    (lambda c: c['parts'].append({'name': 'beacon', 'type': 'beacon'}),
     "free entry 'beacon' was not assembled"),
    # An ad hoc slot that the assembly did not visit.
    (lambda c: c.update(slots=[{'of': 'mast', 'name': 'top'}]),
     "ad hoc slot 'top' of 'mast' matches nothing: "
     "no instance named 'mast' (instances: ['base_link', 'ping'])"),
])
def test_each_mismatch_is_named(change, said):
    """One thing wrong gives one problem, which says what and where."""
    cfg = matching_config()
    change(cfg)
    found = assembly.problems(cfg, manifest())
    assert len(found) == 1, found
    assert found[0].startswith(said), found[0]


def test_a_bare_on_key_is_told_apart_from_an_unknown_key():
    """YAML reads `on:` as true, so the slot's owner gets lost; the hint says so."""
    cfg = yaml.safe_load("""
        base: {type: blueboat_chassis}
        parts:
          - {slot: head, on: ping, type: none}
    """)
    found = assembly.problems(cfg, manifest())
    assert any("bare 'on:' key" in problem and "the key is 'of:'" in problem
               for problem in found), found
    # It is not reported a second time as the unknown key 'True'.
    assert not any('unknown key' in problem for problem in found), found


def test_a_name_used_twice_is_a_problem():
    """Two instances of one part default to one name."""
    twice = manifest('<assembly_part type="ping_singlebeam" name="ping" parent="base_link"/>')
    found = assembly.problems(matching_config(), twice)
    assert len(found) == 1 and found[0].startswith("instance name(s) ['ping'] used more than once")


def test_check_raises_with_every_problem_listed():
    """One error for the whole config, not one per run."""
    cfg = matching_config()
    cfg['colour'] = 'red'
    cfg['parts'].append({'name': 'beacon', 'type': 'beacon'})
    with pytest.raises(assembly.AssemblyError) as error:
        assembly.check(cfg, manifest())
    message = str(error.value)
    assert message.startswith('ASSEMBLY ERROR:')
    assert "unknown key(s) ['colour']" in message
    assert "free entry 'beacon' was not assembled" in message


def write(tmp_path, cfg, urdf=MANIFEST):
    """Write a config and a URDF; return their paths as strings."""
    config, model = tmp_path / 'vehicle.yaml', tmp_path / 'model.urdf'
    config.write_text(cfg if isinstance(cfg, str) else yaml.safe_dump(cfg))
    model.write_text(urdf)
    return [str(config), str(model)]


def test_the_command_line_accepts_a_matching_config(tmp_path, capsys):
    """It says so and returns; an empty file is an empty config."""
    paths = write(tmp_path, matching_config())
    assembly.main(paths)
    assert capsys.readouterr().out == f'{paths[0]}: config matches the assembly\n'
    assembly.main(write(tmp_path, ''))


def test_the_command_line_exits_with_the_problems(tmp_path):
    """A mismatch ends it with the error as the exit message."""
    cfg = matching_config()
    cfg['parts'].append({'slot': 'camera', 'type': 'ping360'})
    with pytest.raises(SystemExit) as stop:
        assembly.main(write(tmp_path, cfg))
    assert str(stop.value.code).startswith('ASSEMBLY ERROR:')
    assert "slot entry 'camera'" in str(stop.value.code)


@pytest.mark.parametrize('argv', [[], ['only_one.yaml'], ['a', 'b', 'c']])
def test_the_command_line_wants_a_config_and_a_urdf(argv):
    """Any other number of arguments ends it with how it is used."""
    with pytest.raises(SystemExit) as stop:
        assembly.main(argv)
    assert 'check_assembly.py <vehicle_config.yaml> <assembled.urdf>' in str(stop.value.code)


def test_the_installed_script_checks_a_config(tmp_path):
    """check_assembly.py is the module's command line: 0 on a match, 1 with the error."""
    good = subprocess.run([str(SCRIPT), *write(tmp_path, matching_config())],
                          capture_output=True, text=True, timeout=60)
    assert good.returncode == 0, good.stderr
    assert 'config matches the assembly' in good.stdout
    cfg = matching_config()
    cfg['parts'].append({'name': 'beacon', 'type': 'beacon'})
    bad = subprocess.run([str(SCRIPT), *write(tmp_path, cfg)],
                         capture_output=True, text=True, timeout=60)
    assert bad.returncode == 1
    assert "ASSEMBLY ERROR:\n  free entry 'beacon' was not assembled" in bad.stderr
