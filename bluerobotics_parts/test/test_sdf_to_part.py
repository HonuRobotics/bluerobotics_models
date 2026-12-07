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
The part bootstrapper on deliveries whose inertia is known in closed form.

sdf_to_part.py writes the first version of a part macro from a modeler's
model.sdf: the visual mesh, the collisions in URDF terms, and an inertia
estimated from those collisions at a uniform density. The deliveries here
are boxes, a cylinder, a sphere and two small meshes, so mass, center of
mass and tensor follow from the textbook formulas, and the macro written is
expanded with the parts library to see that it is a part like any other.
"""

import datetime
import importlib.util
import math
from pathlib import Path
import struct
import subprocess
import xml.etree.ElementTree as ET

from ament_index_python.packages import get_package_prefix
import pytest

SCRIPT = (Path(get_package_prefix('bluerobotics_parts'))
          / 'lib' / 'bluerobotics_parts' / 'sdf_to_part.py')

_spec = importlib.util.spec_from_file_location('sdf_to_part', SCRIPT)
sdf_to_part = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sdf_to_part)

XACRO = '{http://ros.org/wiki/xacro}'
WATER = 1000.0  # kg/m^3, the density the tool assumes unless told

SDF = """<?xml version="1.0"?>
<sdf version="1.9">
  <model name="{part}">
    <link name="{part}_link">
{body}
    </link>
  </model>
</sdf>
"""
VISUAL = ('<visual name="visual">{pose}<geometry><mesh>'
          '<uri>{part}.visual.glb</uri></mesh></geometry></visual>')
NEXT = 'next: add the include line to urdf/parts.xacro and review the file\n'

# A box of 0.1 x 0.2 x 0.3 m: 0.006 m^3, so 6 kg of water, and about its
# center m (b^2 + c^2) / 12 and so on: 0.065, 0.05 and 0.025 kg m^2.
BRICK = '<box><size>0.1 0.2 0.3</size></box>'
# Two of them a metre either side of the origin along x: 12 kg centred on
# the origin. About x nothing moves away from the axis, 2 x 0.065 = 0.13;
# about y and z each brick adds its 6 kg x (1 m)^2: 2 x 6.05 and 2 x 6.025.
TWO_BRICKS_MASS = 12.0
TWO_BRICKS_TENSOR = {'ixx': 0.13, 'iyy': 12.1, 'izz': 12.05, 'ixy': 0, 'ixz': 0, 'iyz': 0}


def collision(name, shape, pose=None):
    """Return a <collision> of the given shape, posed when a pose is given."""
    pose = f'<pose>{pose}</pose>' if pose else ''
    return f'<collision name="{name}">{pose}<geometry>{shape}</geometry></collision>'


def mesh(uri, scale=None):
    """Return a <mesh> shape pointing at a file of the delivery."""
    scale = f'<scale>{scale}</scale>' if scale else ''
    return f'<mesh><uri>{uri}</uri>{scale}</mesh>'


def deliver(models, part, *elements, visual_pose=None, files=None):
    """
    Write a delivery as a modeler hands it over: models/<part>/model.sdf.

    The link carries a visual on <part>.visual.glb, which is delivered with
    it, then the given elements. `files` are more files of the delivery, by
    name. Returns the part's folder.
    """
    folder = models / part
    folder.mkdir(parents=True)
    pose = f'<pose>{visual_pose}</pose>' if visual_pose else ''
    body = [VISUAL.format(part=part, pose=pose), *elements]
    (folder / 'model.sdf').write_text(
        SDF.format(part=part, body='\n'.join(f'      {el}' for el in body)))
    # The tool only asks that the mesh is there; it never opens it.
    (folder / f'{part}.visual.glb').write_bytes(b'glTF')
    for name, data in (files or {}).items():
        (folder / name).write_bytes(data)
    return folder


def two_bricks(models, part='widget'):
    """Deliver a part of two bricks, a metre either side of the origin."""
    return deliver(models, part,
                   collision('port', BRICK, '1 0 0 0 0 0'),
                   collision('starboard', BRICK, '-1 0 0 0 0 0'))


def run(cwd, *argv):
    """Run the installed tool in a folder, as from a shell there."""
    return subprocess.run([str(SCRIPT), *map(str, argv)], cwd=cwd,
                          capture_output=True, text=True, timeout=60)


def reported(part, mass, collisions, out):
    """Return the line the tool prints for a part it wrote."""
    return f'{part:34s} mass={mass:8.3f} kg  collisions={collisions}  -> {out}\n'


def failed(part, why):
    """Return the line the tool prints for a part it could not write."""
    return f'{part:34s} FAILED: {why}\n'


def macros(path, part):
    """Return the two macros of a part file: its info and the part itself."""
    info, macro = ET.parse(path).getroot().findall(f'{XACRO}macro')
    assert (info.get('name'), macro.get('name')) == (f'{part}_info', part)
    return info, macro


def inertial(path, part):
    """Return mass, center of mass and tensor as the part file states them."""
    element = macros(path, part)[1].find('link/inertial')
    assert element.find('origin').get('rpy') == '0 0 0'
    com = [float(v) for v in element.find('origin').get('xyz').split()]
    tensor = {key: float(v) for key, v in element.find('inertia').attrib.items()}
    return float(element.find('mass').get('value')), com, tensor


def stated(path):
    """Return the line of the file's header that says where the inertia is from."""
    line, = [ln for ln in path.read_text().splitlines() if ln.startswith('  Inertia: ')]
    return line[len('  Inertia: '):]


def close(tensor, expected, scale=1.0):
    """Tell whether a tensor is the expected one, to the six digits a file keeps."""
    assert set(tensor) == set(expected)
    return all(tensor[key] == pytest.approx(expected[key] * scale, rel=1e-5, abs=1e-9)
               for key in expected)


def expand(folder, part_file, part, instance):
    """Expand one instance of a bootstrapped part under a base_link; return the URDF."""
    probe = folder / 'probe.urdf.xacro'
    probe.write_text(f"""<?xml version="1.0"?>
<robot name="probe" xmlns:xacro="http://ros.org/wiki/xacro">
  <xacro:include filename="$(find bluerobotics_parts)/urdf/parts.xacro"/>
  <xacro:include filename="{part_file}"/>
  <link name="base_link"/>
  <xacro:{part} {instance}/>
</robot>
""")
    done = subprocess.run(['xacro', str(probe)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    urdf = folder / 'probe.urdf'
    urdf.write_text(done.stdout)
    return urdf


def box_triangles(a, b, c):
    """Return a box from the origin to (a, b, c) as triangles facing outwards."""
    faces = [
        ((0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0)),  # x = 0
        ((1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1)),  # x = a
        ((0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)),  # y = 0
        ((0, 1, 0), (0, 1, 1), (1, 1, 1), (1, 1, 0)),  # y = b
        ((0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0)),  # z = 0
        ((0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)),  # z = c
    ]
    triangles = []
    for face in faces:
        p = [(i * a, j * b, k * c) for i, j, k in face]
        triangles += [(p[0], p[1], p[2]), (p[0], p[2], p[3])]
    return triangles


def wedge_triangles(a, b, c):
    """Return the tetrahedron cut off the first octant at a, b and c, facing outwards."""
    o, pa, pb, pc = (0, 0, 0), (a, 0, 0), (0, b, 0), (0, 0, c)
    return [(o, pb, pa), (o, pa, pc), (o, pc, pb), (pa, pb, pc)]


def binary_stl(triangles):
    """Return a binary STL; its header starts with `solid`, as some exporters write it."""
    data = b'solid exported by a modeler'.ljust(80) + struct.pack('<I', len(triangles))
    for triangle in triangles:
        data += struct.pack('<3f', 0, 0, 0)  # the normal, which nobody reads
        data += b''.join(struct.pack('<3f', *vertex) for vertex in triangle)
        data += b'\x00\x00'
    return data


def ascii_stl(triangles):
    """Return an ASCII STL."""
    lines = ['solid part']
    for triangle in triangles:
        lines += ['facet normal 0 0 0', '  outer loop']
        lines += [f'    vertex {x} {y} {z}' for x, y, z in triangle]
        lines += ['  endloop', 'endfacet']
    return ('\n'.join(lines) + '\nendsolid part\n').encode()


# The wedge with legs 0.6, 0.3 and 0.2 m: a sixth of their product, 0.006 m^3
# and 6 kg of water, centred a quarter of the way along each leg. About its
# center a right tetrahedron has 3 m (b^2 + c^2) / 80 on the diagonal and
# m a b / 80 off it (the product of inertia as URDF signs it).
WEDGE = (0.6, 0.3, 0.2)
WEDGE_MASS = 6.0
WEDGE_COM = (0.15, 0.075, 0.05)
WEDGE_TENSOR = {
    'ixx': 3 * 6 * (0.3 ** 2 + 0.2 ** 2) / 80, 'iyy': 3 * 6 * (0.6 ** 2 + 0.2 ** 2) / 80,
    'izz': 3 * 6 * (0.6 ** 2 + 0.3 ** 2) / 80,
    'ixy': 6 * 0.6 * 0.3 / 80, 'ixz': 6 * 0.6 * 0.2 / 80, 'iyz': 6 * 0.3 * 0.2 / 80}


def test_a_delivery_becomes_a_part_macro(tmp_path):
    """The macro goes to urdf/ next to models/, with the delivery's shapes and inertia."""
    two_bricks(tmp_path / 'models')
    before = datetime.date.today()
    done = run(tmp_path, 'models/widget')
    after = datetime.date.today()
    assert done.returncode == 0, done.stderr
    assert done.stderr == ''
    assert done.stdout == reported('widget', 12, 2, 'urdf/widget.urdf.xacro') + NEXT

    out = tmp_path / 'urdf' / 'widget.urdf.xacro'
    text = out.read_text()
    # The header says where the file came from, when, and how far to trust it.
    assert text.startswith('<?xml version="1.0"?>\n<!--\n  widget part macro.\n')
    assert any('  Bootstrapped from models/widget/model.sdf by scripts/sdf_to_part.py on\n'
               f'  {day.isoformat()}. This file is the part: maintain it by hand from here on.\n'
               in text for day in (before, after))
    assert stated(out) == ('estimated from the delivered collision geometry at 1000 kg/m^3 '
                           '(SDF auto inertia); replace with measured values.')
    assert 'Slots other parts' not in text and 'Reference frames' not in text

    mass, com, tensor = inertial(out, 'widget')
    assert mass == pytest.approx(TWO_BRICKS_MASS)
    assert com == pytest.approx([0, 0, 0], abs=1e-9)
    assert close(tensor, TWO_BRICKS_TENSOR)

    _, macro = macros(out, 'widget')
    # The macro takes what the part contract of parts.xacro asks for.
    assert macro.get('params') == ("name parent xyz:='0 0 0' rpy:='0 0 0' collision:=true "
                                   "joint:=fixed axis:='1 0 0'")
    link = macro.find('link')
    assert link.get('name') == '${name}'
    # The mesh is where the package installs the delivery; no offset, so none is written.
    visual, = link.findall(f'{XACRO}part_visual')
    assert visual.attrib == {
        'mesh': 'package://bluerobotics_parts/models/widget/widget.visual.glb'}
    # The collisions keep their order and can be switched off by the caller.
    switch, = link.findall(f'{XACRO}if')
    assert switch.get('value') == '${collision}'
    assert [(c.find('origin').attrib, c.find('geometry/box').attrib) for c in switch] == [
        ({'xyz': '1 0 0', 'rpy': '0 0 0'}, {'size': '0.1 0.2 0.3'}),
        ({'xyz': '-1 0 0', 'rpy': '0 0 0'}, {'size': '0.1 0.2 0.3'})]


def test_the_macro_is_a_part_the_library_can_mount(tmp_path):
    """Slots, frames, attach point and spin axis given on the command line reach the URDF."""
    two_bricks(tmp_path / 'models')
    done = run(tmp_path, 'models/widget', '--mass', '3', '--axis', '0 0 1',
               '--attach', '0 0 0.01',
               '--slot', 'top=0,0,0.1;accepts=t200_prop_cw,t200_prop_ccw;'
                         'default=t200_prop_cw;joint=continuous',
               '--slot', 'side=0,1,0,0,0,1.5',
               '--frame', 'beam=0,0,-0.044')
    assert done.returncode == 0, done.stderr
    out = tmp_path / 'urdf' / 'widget.urdf.xacro'
    text = out.read_text()
    # The header lists the slots, what fits each and what it holds when left alone.
    assert ('  Slots other parts fit into, as frames <name>_<slot>:\n'
            '    top: t200_prop_cw, t200_prop_ccw; default t200_prop_cw\n'
            '    side: any part; default none\n'
            '  Reference frames, as <name>_<frame>: beam\n-->\n') in text
    # The info macro carries them for the assembly, which reads accepts and default.
    info, macro = macros(out, 'widget')
    table = info.find(f'{XACRO}property')
    assert (table.get('name'), table.get('scope')) == ('part_info', 'parent')
    assert table.get('value').split() == """${dict(
        attach='0 0 0.01',
        slots=dict(
            top=dict(xyz='0 0 0.1', rpy='0 0 0', accepts=['t200_prop_cw', 't200_prop_ccw'],
                     default='t200_prop_cw', joint='continuous'),
            side=dict(xyz='0 1 0', rpy='0 0 1.5', default='none'),
        ),
        frames=dict(
            beam=dict(xyz='0 0 -0.044', rpy='0 0 0'),
        ))}""".split()
    assert "axis:='0 0 1'" in macro.get('params')

    urdf = expand(tmp_path, out, 'widget',
                  'name="probe" parent="base_link" xyz="1 2 3" joint="continuous"')
    check = subprocess.run(['check_urdf', str(urdf)], capture_output=True, text=True,
                           timeout=60)
    assert check.returncode == 0, check.stdout + check.stderr
    robot = ET.parse(urdf).getroot()
    # The part's link, and a massless link per slot and per frame.
    assert [link.get('name') for link in robot.findall('link')] == [
        'base_link', 'probe', 'probe_top', 'probe_side', 'probe_beam']
    joints = {joint.get('name'): joint for joint in robot.findall('joint')}
    assert set(joints) == {'probe_joint', 'probe_top_joint', 'probe_side_joint',
                           'probe_beam_joint'}
    # The attach point, 1 cm up the part, lands on the pose asked for: the
    # part's own frame sits 1 cm below it. It spins about the axis given.
    mount = joints['probe_joint']
    assert mount.get('type') == 'continuous'
    assert mount.find('parent').get('link') == 'base_link'
    assert [float(v) for v in mount.find('origin').get('xyz').split()] == \
        pytest.approx([1, 2, 2.99])
    assert mount.find('axis').get('xyz') == '0 0 1'
    for name, xyz, rpy in (('top', '0 0 0.1', '0 0 0'), ('side', '0 1 0', '0 0 1.5'),
                           ('beam', '0 0 -0.044', '0 0 0')):
        joint = joints[f'probe_{name}_joint']
        assert joint.get('type') == 'fixed'
        assert joint.find('parent').get('link') == 'probe'
        assert joint.find('origin').attrib == {'xyz': xyz, 'rpy': rpy}
    # The link weighs the stated 3 kg and carries its mesh and both bricks,
    probe = robot.findall('link')[1]
    assert probe.find('inertial/mass').get('value') == '3'
    assert probe.find('visual/geometry/mesh').get('filename') == \
        'package://bluerobotics_parts/models/widget/widget.visual.glb'
    assert len(probe.findall('collision')) == 2
    # unless the caller mounts it without contact geometry, as the root here.
    bare = ET.parse(expand(tmp_path, out, 'widget',
                           'name="probe" parent="" collision="false"')).getroot()
    assert bare.findall('joint/parent') and not bare.findall('link/collision')
    assert 'probe_joint' not in [joint.get('name') for joint in bare.findall('joint')]


def test_a_stated_mass_scales_the_estimate(tmp_path):
    """With --mass the geometry gives the tensor's shape and the mass its size."""
    two_bricks(tmp_path / 'models')
    done = run(tmp_path, 'models/widget', '--mass', '3')
    assert done.returncode == 0, done.stderr
    out = tmp_path / 'urdf' / 'widget.urdf.xacro'
    assert done.stdout == reported('widget', 3, 2, 'urdf/widget.urdf.xacro') + NEXT
    mass, com, tensor = inertial(out, 'widget')
    # 3 kg instead of 12: a quarter of every term, about the same center.
    assert mass == pytest.approx(3)
    assert com == pytest.approx([0, 0, 0], abs=1e-9)
    assert close(tensor, TWO_BRICKS_TENSOR, scale=0.25)
    assert stated(out) == ('tensor shape estimated from the collision geometry, scaled from '
                           '12.000 kg at 1000 kg/m^3 to the stated 3 kg.')


def test_the_density_of_the_estimate_can_be_given(tmp_path):
    """At half the density of water the part weighs half, term by term."""
    two_bricks(tmp_path / 'models')
    done = run(tmp_path, 'models/widget', '--density', '500')
    assert done.returncode == 0, done.stderr
    out = tmp_path / 'urdf' / 'widget.urdf.xacro'
    mass, _, tensor = inertial(out, 'widget')
    assert mass == pytest.approx(6)
    assert close(tensor, TWO_BRICKS_TENSOR, scale=0.5)
    assert stated(out).startswith(
        'estimated from the delivered collision geometry at 500 kg/m^3 ')


def test_every_delivery_of_a_folder_is_bootstrapped(tmp_path):
    """--all takes each folder with a model.sdf, in order; the shapes keep their numbers."""
    models = tmp_path / 'models'
    # A can lying along y: the cylinder's own axis is z, rolled a quarter turn.
    deliver(models, 'can', collision(
        'can', '<cylinder><radius>0.1</radius><length>0.4</length></cylinder>',
        '0 0 0 1.5707963267948966 0 0'))
    deliver(models, 'ball', collision('ball', '<sphere><radius>0.1</radius></sphere>',
                                      '0.5 0 0 0 0 0'))
    deliver(models, 'brick', collision('brick', BRICK))
    # Not a delivery: a folder without a model.sdf, and a loose file.
    (models / 'textures').mkdir()
    (models / 'parts.csv').write_text('part,mass\n')

    can_mass = WATER * math.pi * 0.1 ** 2 * 0.4
    ball_mass = WATER * 4 / 3 * math.pi * 0.1 ** 3
    out_dir = tmp_path / 'generated' / 'urdf'
    done = run(tmp_path, '--all', 'models', '--out-dir', 'generated/urdf')
    assert done.returncode == 0, done.stderr
    assert done.stdout == (
        reported('ball', ball_mass, 1, 'generated/urdf/ball.urdf.xacro')
        + reported('brick', 6, 1, 'generated/urdf/brick.urdf.xacro')
        + reported('can', can_mass, 1, 'generated/urdf/can.urdf.xacro') + NEXT)
    assert sorted(path.name for path in out_dir.iterdir()) == [
        'ball.urdf.xacro', 'brick.urdf.xacro', 'can.urdf.xacro']

    # A solid cylinder: m r^2 / 2 about its axis, here y, and
    # m (3 r^2 + l^2) / 12 about the other two.
    mass, com, tensor = inertial(out_dir / 'can.urdf.xacro', 'can')
    across = can_mass * (3 * 0.1 ** 2 + 0.4 ** 2) / 12
    assert mass == pytest.approx(can_mass, rel=1e-5)
    assert com == pytest.approx([0, 0, 0], abs=1e-9)
    assert close(tensor, {'ixx': across, 'iyy': can_mass * 0.1 ** 2 / 2, 'izz': across,
                          'ixy': 0, 'ixz': 0, 'iyz': 0})
    _, macro = macros(out_dir / 'can.urdf.xacro', 'can')
    shape, = macro.findall(f'link/{XACRO}if/collision')
    assert shape.find('origin').attrib == {'xyz': '0 0 0', 'rpy': '1.5708 0 0'}
    assert shape.find('geometry/cylinder').attrib == {'radius': '0.1', 'length': '0.4'}

    # A solid sphere: 2 m r^2 / 5 about any axis through its center, which
    # is where the collision puts it.
    mass, com, tensor = inertial(out_dir / 'ball.urdf.xacro', 'ball')
    around = 2 * ball_mass * 0.1 ** 2 / 5
    assert mass == pytest.approx(ball_mass, rel=1e-5)
    assert com == pytest.approx([0.5, 0, 0], abs=1e-9)
    assert close(tensor, {'ixx': around, 'iyy': around, 'izz': around,
                          'ixy': 0, 'ixz': 0, 'iyz': 0})
    _, macro = macros(out_dir / 'ball.urdf.xacro', 'ball')
    shape, = macro.findall(f'link/{XACRO}if/collision')
    assert shape.find('origin').attrib == {'xyz': '0.5 0 0', 'rpy': '0 0 0'}
    assert shape.find('geometry/sphere').attrib == {'radius': '0.1'}

    mass, com, tensor = inertial(out_dir / 'brick.urdf.xacro', 'brick')
    assert mass == pytest.approx(6)
    assert close(tensor, {'ixx': 0.065, 'iyy': 0.05, 'izz': 0.025,
                          'ixy': 0, 'ixz': 0, 'iyz': 0})


def test_a_collision_mesh_is_integrated(tmp_path):
    """A delivery with only a mesh to collide with: its volume gives the inertia."""
    deliver(tmp_path / 'models', 'wedge',
            collision('hull', mesh('wedge.collision.stl'), '1 2 3 0 0 0'),
            files={'wedge.collision.stl': ascii_stl(wedge_triangles(*WEDGE))})
    done = run(tmp_path, 'models/wedge')
    assert done.returncode == 0, done.stderr
    assert done.stdout == reported('wedge', 6, 1, 'urdf/wedge.urdf.xacro') + NEXT
    out = tmp_path / 'urdf' / 'wedge.urdf.xacro'
    mass, com, tensor = inertial(out, 'wedge')
    assert mass == pytest.approx(WEDGE_MASS)
    # The center moves with the collision's pose; the tensor about it does not.
    assert com == pytest.approx([1 + 0.15, 2 + 0.075, 3 + 0.05])
    assert close(tensor, WEDGE_TENSOR)
    _, macro = macros(out, 'wedge')
    shape, = macro.findall(f'link/{XACRO}if/collision')
    assert shape.find('origin').attrib == {'xyz': '1 2 3', 'rpy': '0 0 0'}
    assert shape.find('geometry/mesh').attrib == {
        'filename': 'package://bluerobotics_parts/models/wedge/wedge.collision.stl',
        'scale': '1 1 1'}


def test_meshes_and_primitives_add_up(tmp_path):
    """A brick as a primitive and its twin as a mesh in millimetres weigh as two bricks."""
    # The mesh has a corner at its origin, so its center is at half its size:
    # posed at (-1.05, -0.1, -0.15) it is centred a metre behind the origin.
    deliver(tmp_path / 'models', 'crate',
            collision('port', BRICK, '1 0 0 0 0 0'),
            collision('starboard', mesh('crate.collision.stl', '0.001 0.001 0.001'),
                      '-1.05 -0.1 -0.15 0 0 0'),
            files={'crate.collision.stl': binary_stl(box_triangles(100, 200, 300))})
    done = run(tmp_path, 'models/crate')
    assert done.returncode == 0, done.stderr
    assert done.stdout == reported('crate', 12, 2, 'urdf/crate.urdf.xacro') + NEXT
    out = tmp_path / 'urdf' / 'crate.urdf.xacro'
    mass, com, tensor = inertial(out, 'crate')
    assert mass == pytest.approx(TWO_BRICKS_MASS)
    assert com == pytest.approx([0, 0, 0], abs=1e-9)
    assert close(tensor, TWO_BRICKS_TENSOR)
    _, macro = macros(out, 'crate')
    box, hull = macro.findall(f'link/{XACRO}if/collision')
    assert box.find('geometry/box').get('size') == '0.1 0.2 0.3'
    assert hull.find('geometry/mesh').attrib == {
        'filename': 'package://bluerobotics_parts/models/crate/crate.collision.stl',
        'scale': '0.001 0.001 0.001'}


def test_an_existing_macro_is_kept_unless_forced(tmp_path):
    """Once written the file is the part: a second run refuses to touch it."""
    two_bricks(tmp_path / 'models')
    out = tmp_path / 'urdf' / 'widget.urdf.xacro'
    out.parent.mkdir()
    out.write_text('<!-- tuned by hand -->\n')
    done = run(tmp_path, 'models/widget')
    assert done.returncode == 1
    assert done.stdout == ''
    assert done.stderr == failed(
        'widget', 'urdf/widget.urdf.xacro exists; it is the part now. Use --force to overwrite')
    assert out.read_text() == '<!-- tuned by hand -->\n'

    done = run(tmp_path, 'models/widget', '--force')
    assert done.returncode == 0, done.stderr
    assert done.stdout == reported('widget', 12, 2, 'urdf/widget.urdf.xacro') + NEXT
    assert inertial(out, 'widget')[0] == pytest.approx(12)


def test_a_visual_may_be_offset_but_not_turned(tmp_path):
    """A translation goes to part_visual; a rotation has no place there and is refused."""
    models = tmp_path / 'models'
    deliver(models, 'offset', collision('body', BRICK), visual_pose='0.1 0 -0.2 0 0 0')
    deliver(models, 'turned', collision('body', BRICK), visual_pose='0 0 0 0 0 1.57')
    done = run(tmp_path, '--all', 'models')
    assert done.returncode == 1
    assert done.stderr == failed('turned', 'turned: visual pose with a rotation is not '
                                 'supported; deliver the mesh in the part frame')
    # One failure does not stop the rest, but the closing hint is kept back.
    assert done.stdout == reported('offset', 6, 1, 'urdf/offset.urdf.xacro')
    assert not (tmp_path / 'urdf' / 'turned.urdf.xacro').exists()
    _, macro = macros(tmp_path / 'urdf' / 'offset.urdf.xacro', 'offset')
    assert macro.find(f'link/{XACRO}part_visual').attrib == {
        'mesh': 'package://bluerobotics_parts/models/offset/offset.visual.glb',
        'xyz': '0.1 0 -0.2'}


def test_deliveries_that_cannot_be_converted_are_named(tmp_path):
    """Each broken delivery gets one line saying what is wrong with it; none gets a file."""
    models = tmp_path / 'models'
    inside_out = [tuple(reversed(triangle)) for triangle in box_triangles(0.1, 0.2, 0.3)]
    deliver(models, 'bad_pose', collision('body', BRICK, '1 2 3'))
    deliver(models, 'capsule', collision(
        'body', '<capsule><radius>0.1</radius><length>1</length></capsule>'))
    deliver(models, 'empty_geometry', collision('body', ''))
    deliver(models, 'inside_out', collision('hull', mesh('hull.stl')),
            files={'hull.stl': binary_stl(inside_out)})
    deliver(models, 'lost_hull', collision('hull', mesh('hull.stl')))
    deliver(models, 'lost_mesh').joinpath('lost_mesh.visual.glb').unlink()
    deliver(models, 'malformed').joinpath('model.sdf').write_text('<sdf version="1.9"><model>')
    deliver(models, 'no_collision')
    deliver(models, 'no_geometry', '<collision name="body"/>')
    deliver(models, 'no_model').joinpath('model.sdf').write_text('<sdf version="1.9"/>')
    deliver(models, 'no_visual_mesh', '<visual name="marker"><geometry>'
            '<box><size>1 1 1</size></box></geometry></visual>', collision('body', BRICK))
    deliver(models, 'two_links').joinpath('model.sdf').write_text(
        '<sdf version="1.9"><model name="two_links"><link name="a"/><link name="b"/>'
        '</model></sdf>')
    # SDF wants every collision named, so its own reader turns this one down.
    deliver(models, 'unnamed', '<collision><geometry>' + BRICK + '</geometry></collision>')

    def sdf(part):
        return f'models/{part}/model.sdf'

    shapes = 'URDF expresses only box, cylinder, sphere, mesh'
    expected = {
        'bad_pose': "bad pose: '1 2 3'",
        'capsule': f"{sdf('capsule')}: collision 'body' uses capsule geometry; {shapes}",
        'empty_geometry':
            f"{sdf('empty_geometry')}: collision 'body' uses no geometry; {shapes}",
        'inside_out': 'hull.stl: mesh volume -0.006, not a closed outward mesh',
        'lost_hull': f"{sdf('lost_hull')}: collision mesh hull.stl not delivered",
        'lost_mesh': f"{sdf('lost_mesh')}: visual mesh lost_mesh.visual.glb not delivered",
        'malformed': f"{sdf('malformed')}: not well formed XML "
                     '(no element found: line 1, column 26)',
        'no_collision': 'no collision geometry to estimate inertia from; '
                        'write the part by hand',
        'no_geometry': f"{sdf('no_geometry')}: collision 'body' uses no geometry; {shapes}",
        'no_model': f"{sdf('no_model')}: no <model> in it",
        'no_visual_mesh': f"{sdf('no_visual_mesh')}: visual without a mesh uri",
        'two_links': f"{sdf('two_links')}: expected one link, found 2",
    }
    done = run(tmp_path, '--all', 'models')
    assert done.returncode == 1
    assert done.stdout == ''
    said, unnamed = done.stderr.split(failed('unnamed', '')[:-1], 1)
    assert said == ''.join(failed(part, why) for part, why in expected.items())
    # The reader's own complaint follows, so the modeler sees which element it is.
    assert unnamed.startswith('gz sdf auto inertia failed for unnamed:\n')
    assert 'Required attribute[name] in element[collision]' in unnamed
    assert list((tmp_path / 'urdf').iterdir()) == []


def test_a_delivery_broken_in_a_way_nobody_foresaw_does_not_stop_the_folder(tmp_path):
    """It is named with the error it ran into, and the deliveries after it are still read."""
    models = tmp_path / 'models'
    cut_short = binary_stl(box_triangles(0.1, 0.2, 0.3))[:-20]
    deliver(models, 'box_without_size', collision('body', '<box/>'))
    # Between two broken ones, as the tool takes them.
    deliver(models, 'brick', collision('body', BRICK))
    deliver(models, 'can_without_radius', collision(
        'body', '<cylinder><length>0.4</length></cylinder>'))
    deliver(models, 'hull_cut_short', collision('hull', mesh('hull.stl')),
            files={'hull.stl': cut_short})
    deliver(models, 'mesh_without_uri', collision('hull', '<mesh/>'))
    deliver(models, 'words_in_a_pose', collision('body', BRICK, 'a little to the left'))

    # The error is Python's own, so only its kind is held to.
    errors = {
        'box_without_size': 'AttributeError',
        'can_without_radius': 'TypeError',
        'hull_cut_short': 'error',  # struct.error
        'mesh_without_uri': 'TypeError',
        'words_in_a_pose': 'ValueError',
    }
    done = run(tmp_path, '--all', 'models')
    assert done.returncode == 1
    assert done.stdout == reported('brick', 6, 1, 'urdf/brick.urdf.xacro')
    said = done.stderr.splitlines()
    assert len(said) == len(errors), done.stderr
    for line, (part, error) in zip(said, errors.items()):
        assert line.startswith(failed(part, f'{error}: ')[:-1]), line
    assert [path.name for path in (tmp_path / 'urdf').iterdir()] == ['brick.urdf.xacro']


def test_a_folder_that_is_not_a_delivery_is_reported(tmp_path):
    """Named on its own, a folder without a model.sdf fails; under --all there is nothing."""
    (tmp_path / 'models' / 'sketches').mkdir(parents=True)
    done = run(tmp_path, 'models/sketches')
    assert done.returncode == 1
    assert done.stderr == failed('sketches', 'models/sketches/model.sdf missing')
    done = run(tmp_path, '--all', 'models')
    assert done.returncode == 1
    assert (done.stdout, done.stderr) == ('', 'no delivered parts found\n')


def test_a_part_folder_has_to_be_given(tmp_path):
    """Without one the tool says how it is called."""
    done = run(tmp_path)
    assert done.returncode == 2
    assert 'the following arguments are required: paths' in done.stderr
    assert not (tmp_path / 'urdf').exists()


@pytest.mark.parametrize('option, spec, said', [
    ('--slot', 'top=0,0', "bad --slot 'top=0,0'; expected name=x,y,z[,r,p,y]"),
    ('--slot', 'top=0,0,0.1;colour=red',
     "bad --slot option 'colour=red' in 'top=0,0,0.1;colour=red'"),
    ('--slot', 'top=0,0,0.1;accepts=t200_prop_cw;default=ping360',
     "--slot top: default 'ping360' is not in accepts"),
    ('--frame', 'beam=0,0', "bad --frame 'beam=0,0'; expected name=x,y,z[,r,p,y]"),
    ('--frame', 'beam=0,0,0;joint=fixed', "--frame takes no options: 'beam=0,0,0;joint=fixed'"),
])
def test_a_slot_or_frame_that_cannot_be_read_stops_the_part(tmp_path, option, spec, said):
    """A wrong mount point on the command line: the reason, and no macro."""
    two_bricks(tmp_path / 'models')
    done = run(tmp_path, 'models/widget', option, spec)
    assert done.returncode == 1
    assert done.stderr == failed('widget', said)
    assert not (tmp_path / 'urdf' / 'widget.urdf.xacro').exists()


def test_a_slot_is_a_named_pose_with_options():
    """name=x,y,z[,r,p,y], then what fits, the default occupant and its joint."""
    slot = sdf_to_part.parse_slot
    assert slot('top=0,0,0.1') == ('top', {'xyz': '0 0 0.1', 'rpy': '0 0 0'})
    assert slot('side=-0.52,0.301,-0.117,0,1.5708,0') == (
        'side', {'xyz': '-0.52 0.301 -0.117', 'rpy': '0 1.5708 0'})
    assert slot('prop=1,2,3;accepts=cw,ccw;default=ccw;joint=continuous') == (
        'prop', {'xyz': '1 2 3', 'rpy': '0 0 0', 'accepts': ['cw', 'ccw'],
                 'default': 'ccw', 'joint': 'continuous'})
    # A slot that takes some parts may still be empty by default, said or not.
    assert slot('prop=1,2,3;accepts=cw;default=none')[1]['default'] == 'none'
    assert 'default' not in slot('prop=1,2,3;accepts=cw')[1]
    # With no list of what fits, any default goes.
    assert slot('prop=1,2,3;default=ping360')[1] == {
        'xyz': '1 2 3', 'rpy': '0 0 0', 'default': 'ping360'}


@pytest.mark.parametrize('spec', [
    'top',              # no pose
    '=1,2,3',           # no name
    'top=1,2',          # too few numbers
    'top=1,2,3,4',      # neither a position nor a pose
    'top=1,2,3,4,5,6,7',
    'top=1,two,3',      # not a number
])
def test_a_pose_needs_a_name_and_three_or_six_numbers(spec):
    """Anything else is refused with the form expected."""
    with pytest.raises(sdf_to_part.ConversionError) as error:
        sdf_to_part.parse_pose_spec(spec, '--frame')
    assert str(error.value) == f'bad --frame {spec!r}; expected name=x,y,z[,r,p,y]'


def test_an_sdf_pose_is_six_numbers_or_nothing():
    """A missing <pose> is the identity; any other count is an error."""
    assert sdf_to_part.parse_pose(None) == [0, 0, 0, 0, 0, 0]
    assert sdf_to_part.parse_pose(' 1 2 3  0.1 0.2 0.3 ') == [1, 2, 3, 0.1, 0.2, 0.3]
    with pytest.raises(sdf_to_part.ConversionError):
        sdf_to_part.parse_pose('1 2 3 4 5 6 7')


def test_numbers_are_written_with_six_digits():
    """Enough for a millimetre in a kilometre; no trailing zeros."""
    assert sdf_to_part.fmt(1.5707963267948966) == '1.5708'
    assert sdf_to_part.fmt(0.1 + 0.2) == '0.3'
    assert sdf_to_part.fmt(12.0) == '12'
    assert sdf_to_part.fmt_xyz([1.0, -0.52, 1e-7]) == '1 -0.52 1e-07'


def test_both_kinds_of_stl_give_the_same_triangles(tmp_path):
    """Binary, even with a header that starts like text, and ASCII."""
    triangles = box_triangles(0.5, 0.25, 2)
    (tmp_path / 'binary.stl').write_bytes(binary_stl(triangles))
    (tmp_path / 'ascii.stl').write_bytes(ascii_stl(triangles))
    for name in ('binary.stl', 'ascii.stl'):
        read = sdf_to_part.read_stl(tmp_path / name)
        assert [tuple(tuple(vertex) for vertex in triangle) for triangle in read] == triangles


def test_a_mesh_is_weighed_by_its_volume(tmp_path):
    """Mass, center and tensor of a wedge and of a scaled box, against the formulas."""
    path = tmp_path / 'wedge.stl'
    path.write_bytes(ascii_stl(wedge_triangles(*WEDGE)))
    mass, com, tensor = sdf_to_part.mesh_inertia(path, [1, 1, 1], WATER)
    assert mass == pytest.approx(WEDGE_MASS)
    assert com == pytest.approx(WEDGE_COM)
    assert tensor == pytest.approx(WEDGE_TENSOR)

    # A box of 1 x 2 x 3 scaled to 0.1 x 0.2 x 0.3: the brick, a corner at the origin.
    path = tmp_path / 'box.stl'
    path.write_bytes(binary_stl(box_triangles(1, 2, 3)))
    mass, com, tensor = sdf_to_part.mesh_inertia(path, [0.1, 0.1, 0.1], WATER)
    assert mass == pytest.approx(6)
    assert com == pytest.approx([0.05, 0.1, 0.15])
    assert tensor == pytest.approx({'ixx': 0.065, 'iyy': 0.05, 'izz': 0.025,
                                    'ixy': 0, 'ixz': 0, 'iyz': 0}, abs=1e-12)
    # At another density only the mass and the tensor change, in proportion.
    lighter = sdf_to_part.mesh_inertia(path, [0.1, 0.1, 0.1], 250.0)
    assert lighter[0] == pytest.approx(1.5)
    assert lighter[1] == pytest.approx(com)
    assert lighter[2]['ixx'] == pytest.approx(0.065 / 4)


def test_bodies_combine_about_their_common_center():
    """Masses add, the center is their mean, and each body adds m d^2 off the axis."""
    none = dict.fromkeys(('ixx', 'ixy', 'ixz', 'iyy', 'iyz', 'izz'), 0.0)
    # 1 kg at the origin and 3 kg four metres along x balance at x = 3:
    # 1 x 3^2 + 3 x 1^2 = 12 about y and about z, nothing about x.
    mass, com, tensor = sdf_to_part.combine([(1.0, [0, 0, 0], none), (3.0, [4, 0, 0], none)])
    assert (mass, com) == (4.0, [3.0, 0.0, 0.0])
    assert tensor == dict(none, iyy=12.0, izz=12.0)
    # 1 kg at (1, 1, 0) and at (-1, -1, 0): each is 1 m from x and from y and
    # sqrt(2) m from z, and both lie where x y is positive, so ixy is -2.
    own = dict(none, ixx=0.5, iyy=0.5, izz=0.5)
    mass, com, tensor = sdf_to_part.combine([(1.0, [1, 1, 0], own), (1.0, [-1, -1, 0], own)])
    assert (mass, com) == (2.0, [0.0, 0.0, 0.0])
    assert tensor == dict(none, ixx=3.0, iyy=3.0, izz=5.0, ixy=-2.0)
