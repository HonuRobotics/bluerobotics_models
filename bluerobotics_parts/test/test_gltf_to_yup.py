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
The Z up to Y up converter on a GLB of one triangle, built by hand.

gltf_to_yup.py turns every position, normal and tangent of a binary glTF a
quarter turn about x, (x, y, z) -> (x, z, -y), in place. The file here is
small enough to write the turned numbers down: three vertices, their
normals, tangents, texture coordinates and indices. Every value is a small
integer, so it is exact as a float32 and the checks are equalities.
"""

import importlib.util
import json
from pathlib import Path
import struct
import subprocess

from ament_index_python.packages import get_package_prefix
import pytest

SCRIPT = (Path(get_package_prefix('bluerobotics_parts'))
          / 'lib' / 'bluerobotics_parts' / 'gltf_to_yup.py')

_spec = importlib.util.spec_from_file_location('gltf_to_yup', SCRIPT)
gltf_to_yup = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gltf_to_yup)

MAGIC = 0x46546C67  # 'glTF'
FLOAT, USHORT = 5126, 5123

# The delivery, Z up, and next to each value what a quarter turn makes of it.
POSITIONS = [(1, 2, 3), (4, 5, 6), (-7, 8, -9)]
POSITIONS_YUP = [(1, 3, -2), (4, 6, -5), (-7, -9, -8)]
NORMALS = [(0, 0, 1), (0, 1, 0), (1, 0, 0)]
NORMALS_YUP = [(0, 1, 0), (0, 0, -1), (1, 0, 0)]
# A tangent's fourth number is its handedness, which a rotation leaves alone.
TANGENTS = [(0, 1, 0, 1), (0, 0, 1, -1), (1, 0, 0, 1)]
TANGENTS_YUP = [(0, 0, -1, 1), (0, 1, 0, -1), (1, 0, 0, 1)]
TEXCOORDS = [(0, 0), (1, 0), (0, 1)]
INDICES = (0, 1, 2)
# The bounds of the positions above, before and after: x from -7 to 4 either
# way; the old z, -9 to 6, is the new y; the old y, 2 to 8, is the new -z.
BOUNDS = ([-7, 2, -9], [4, 8, 6])
BOUNDS_YUP = ([-7, -9, -8], [4, 6, -2])


def floats(rows):
    """Return rows of numbers packed as little endian float32."""
    return b''.join(struct.pack(f'<{len(row)}f', *row) for row in rows)


def container(doc, blob, version=2, json_kind=b'JSON', bin_kind=b'BIN\x00'):
    """Return the bytes of a GLB holding a document and a binary chunk."""
    payload = json.dumps(doc).encode()
    payload += b' ' * (-len(payload) % 4)
    return (struct.pack('<III', MAGIC, version, 28 + len(payload) + len(blob))
            + struct.pack('<I4s', len(payload), json_kind) + payload
            + struct.pack('<I4s', len(blob), bin_kind) + blob)


def triangle(position_type=FLOAT):
    """
    Return the document and the binary chunk of the one triangle delivery.

    Positions, normals, tangents and texture coordinates each have a buffer
    view of their own, then the indices. Two primitives share the accessors,
    as two materials on one mesh would.
    """
    chunks = [floats(POSITIONS), floats(NORMALS), floats(TANGENTS),
              floats(TEXCOORDS), struct.pack('<3H', *INDICES) + b'\x00\x00']
    views, offset = [], 0
    for chunk in chunks:
        views.append({'buffer': 0, 'byteOffset': offset, 'byteLength': len(chunk)})
        offset += len(chunk)
    attributes = {'POSITION': 0, 'NORMAL': 1, 'TANGENT': 2, 'TEXCOORD_0': 3}
    doc = {
        'asset': {'version': '2.0'},
        'buffers': [{'byteLength': offset}],
        'bufferViews': views,
        'accessors': [
            {'bufferView': 0, 'componentType': position_type, 'count': 3, 'type': 'VEC3',
             'min': list(BOUNDS[0]), 'max': list(BOUNDS[1])},
            {'bufferView': 1, 'componentType': FLOAT, 'count': 3, 'type': 'VEC3'},
            {'bufferView': 2, 'componentType': FLOAT, 'count': 3, 'type': 'VEC4'},
            {'bufferView': 3, 'componentType': FLOAT, 'count': 3, 'type': 'VEC2'},
            {'bufferView': 4, 'componentType': USHORT, 'count': 3, 'type': 'SCALAR'},
        ],
        'meshes': [{'primitives': [{'attributes': attributes, 'indices': 4},
                                   {'attributes': dict(attributes), 'indices': 4}]}],
        'nodes': [{'mesh': 0, 'translation': [1, 2, 3]}, {'name': 'empty'}],
        'scenes': [{'nodes': [0, 1]}],
    }
    return doc, b''.join(chunks)


def read(path):
    """Return the document and the binary chunk of a GLB, checking its framing."""
    data = path.read_bytes()
    magic, version, total = struct.unpack_from('<III', data, 0)
    assert (magic, version, total) == (MAGIC, 2, len(data))
    json_length, json_kind = struct.unpack_from('<I4s', data, 12)
    # A chunk ends on a four byte boundary, the document padded with spaces.
    assert json_kind == b'JSON' and json_length % 4 == 0
    bin_length, bin_kind = struct.unpack_from('<I4s', data, 20 + json_length)
    assert bin_kind == b'BIN\x00'
    blob = data[28 + json_length:]
    assert len(blob) == bin_length
    return json.loads(data[20:20 + json_length]), blob


def rows(blob, view, width, count=3, stride=None, start=0):
    """Return `count` rows of `width` float32 read from a buffer view."""
    at = view['byteOffset'] + start
    stride = stride or 4 * width
    return [struct.unpack_from(f'<{width}f', blob, at + i * stride) for i in range(count)]


def run(*paths):
    """Run the installed tool on the given files."""
    return subprocess.run([str(SCRIPT), *map(str, paths)],
                          capture_output=True, text=True, timeout=60)


def test_a_z_up_delivery_is_turned_to_y_up_in_place(tmp_path):
    """Positions, normals and tangents take the quarter turn; the rest stays."""
    path = tmp_path / 'part.visual.glb'
    doc, blob = triangle()
    path.write_bytes(container(doc, blob))
    done = run(path)
    assert done.returncode == 0, done.stderr
    # Two primitives share three accessors: each is turned once, not twice.
    assert done.stdout == f'{path}: rotated 3 accessors to Y-up\n'

    turned, out = read(path)
    views = turned['bufferViews']
    assert rows(out, views[0], 3) == POSITIONS_YUP
    assert rows(out, views[1], 3) == NORMALS_YUP
    assert rows(out, views[2], 4) == TANGENTS_YUP
    # Texture coordinates and indices are not directions: byte for byte as delivered.
    assert len(out) == len(blob)
    assert out[views[3]['byteOffset']:] == blob[views[3]['byteOffset']:]
    # The declared bounds follow the positions, so viewers still frame the mesh.
    assert (turned['accessors'][0]['min'], turned['accessors'][0]['max']) == BOUNDS_YUP
    # A node's translation is a position too; a node without one is left as it is.
    assert turned['nodes'] == [{'mesh': 0, 'translation': [1, 3, -2]}, {'name': 'empty'}]
    # Nothing else in the document changes.
    for key in ('asset', 'buffers', 'bufferViews', 'meshes', 'scenes'):
        assert turned[key] == doc[key]
    assert turned['accessors'][1:] == doc['accessors'][1:]


def test_interleaved_attributes_are_found_by_stride_and_offset(tmp_path):
    """A position and a normal per vertex in one buffer view, 24 bytes apart."""
    path = tmp_path / 'interleaved.glb'
    blob = b''.join(floats([p, n]) for p, n in zip(POSITIONS, NORMALS))
    doc = {
        'asset': {'version': '2.0'},
        'buffers': [{'byteLength': len(blob)}],
        'bufferViews': [{'buffer': 0, 'byteOffset': 0, 'byteLength': len(blob),
                         'byteStride': 24}],
        'accessors': [
            {'bufferView': 0, 'byteOffset': 0, 'componentType': FLOAT, 'count': 3,
             'type': 'VEC3', 'min': list(BOUNDS[0]), 'max': list(BOUNDS[1])},
            {'bufferView': 0, 'byteOffset': 12, 'componentType': FLOAT, 'count': 3,
             'type': 'VEC3'},
        ],
        'meshes': [{'primitives': [{'attributes': {'POSITION': 0, 'NORMAL': 1}}]}],
    }
    path.write_bytes(container(doc, blob))
    done = run(path)
    assert done.returncode == 0, done.stderr
    assert done.stdout == f'{path}: rotated 2 accessors to Y-up\n'
    turned, out = read(path)
    view = turned['bufferViews'][0]
    assert rows(out, view, 3, stride=24) == POSITIONS_YUP
    assert rows(out, view, 3, stride=24, start=12) == NORMALS_YUP


def test_four_quarter_turns_give_the_delivery_back(tmp_path):
    """The tool is a rotation: it loses nothing, and a second run is not a no-op."""
    path = tmp_path / 'part.glb'
    doc, blob = triangle()
    path.write_bytes(container(doc, blob))
    assert run(path).returncode == 0
    # Twice is half a turn about x: y and z change sign.
    assert run(path).returncode == 0
    half, out = read(path)
    assert rows(out, half['bufferViews'][0], 3) == [(1, -2, -3), (4, -5, -6), (-7, -8, 9)]
    assert run(path).returncode == 0
    assert run(path).returncode == 0
    full, out = read(path)
    assert out == blob
    assert full == doc


def test_every_file_named_is_converted(tmp_path):
    """Several deliveries in one run, each reported on its own line."""
    paths = [tmp_path / 'a.glb', tmp_path / 'b.glb']
    for path in paths:
        path.write_bytes(container(*triangle()))
    done = run(*paths)
    assert done.returncode == 0, done.stderr
    assert done.stdout == ''.join(f'{p}: rotated 3 accessors to Y-up\n' for p in paths)
    for path in paths:
        turned, out = read(path)
        assert rows(out, turned['bufferViews'][0], 3) == POSITIONS_YUP


def test_a_file_with_no_mesh_is_rewritten_unturned(tmp_path):
    """Nothing to rotate is not an error: the tool says it turned nothing."""
    path = tmp_path / 'empty.glb'
    path.write_bytes(container({'asset': {'version': '2.0'}}, b''))
    assert gltf_to_yup.convert(path) == 0
    assert read(path) == ({'asset': {'version': '2.0'}}, b'')


def refused(tmp_path, data):
    """Run the tool on a file of the given bytes; return the run once it is refused."""
    path = tmp_path / 'bad.glb'
    path.write_bytes(data)
    done = run(path)
    assert done.returncode == 1
    assert done.stdout == ''
    # A refusal leaves the delivery exactly as it was.
    assert path.read_bytes() == data
    assert done.stderr.startswith(f'{path}: ')
    return done.stderr[len(f'{path}: '):].strip()


def test_a_file_that_is_not_a_glb_is_refused(tmp_path):
    """Another magic number or another version of the container."""
    text = b'{"asset": {"version": "2.0"}}'.ljust(64)
    assert refused(tmp_path, text) == 'not a binary glTF 2.0 file'
    old = container(*triangle(), version=1)
    assert refused(tmp_path, old) == 'not a binary glTF 2.0 file'


def test_chunks_of_the_wrong_kind_are_refused(tmp_path):
    """The document comes first and the binary chunk second, each with its tag."""
    doc, blob = triangle()
    assert refused(tmp_path, container(doc, blob, json_kind=b'BIN\x00')) == \
        'first chunk is not JSON'
    assert refused(tmp_path, container(doc, blob, bin_kind=b'JUNK')) == \
        'second chunk is not BIN'


def test_positions_that_are_not_float32_are_refused(tmp_path):
    """Quantized positions (integers) would be misread as floats."""
    doc, blob = triangle(position_type=USHORT)
    assert refused(tmp_path, container(doc, blob)) == 'POSITION accessor is not float32'


@pytest.mark.parametrize('transform', [
    {'rotation': [0, 0, 0, 1]},
    {'matrix': [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]},
])
def test_a_node_that_turns_is_refused(tmp_path, transform):
    """A node's rotation or matrix is not converted, so the tool says so."""
    doc, blob = triangle()
    doc['nodes'][1].update(transform)
    assert refused(tmp_path, container(doc, blob)) == \
        'node with a rotation/matrix transform; convert this one by hand'


@pytest.mark.parametrize('argv', [[], ['-h'], ['--help']])
def test_without_a_file_it_says_how_it_is_used(argv):
    """No argument, or a request for help, prints the description and converts nothing."""
    done = subprocess.run([str(SCRIPT), *argv], capture_output=True, text=True, timeout=60)
    assert done.returncode == 1
    assert done.stdout == ''
    assert 'gltf_to_yup.py models/<part>/<part>.visual.glb [more.glb ...]' in done.stderr
    assert '(x, y, z) -> (x, z, -y)' in done.stderr
