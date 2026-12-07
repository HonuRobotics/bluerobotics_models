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
The review world: every part macro as a model of its own, on a grid.

parts_check_world.py expands each part alone, converts it to SDF as Gazebo
would, and lays the models out five to a row, 1.6 m apart, 0.8 m up. The
tests run it as a person would, on the installed catalog and on a folder
that names two parts of it, and read the world back.
"""

import importlib.util
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET

from ament_index_python.packages import get_package_prefix, get_package_share_directory
import pytest

SCRIPT = (Path(get_package_prefix('bluerobotics_parts'))
          / 'lib' / 'bluerobotics_parts' / 'parts_check_world.py')
URDF_DIR = Path(get_package_share_directory('bluerobotics_parts')) / 'urdf'

_spec = importlib.util.spec_from_file_location('parts_check_world', SCRIPT)
parts_check_world = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(parts_check_world)


def run(*argv):
    """Run the installed tool with the given arguments."""
    return subprocess.run([str(SCRIPT), *map(str, argv)],
                          capture_output=True, text=True, timeout=110)


def models(world):
    """Return the models of a world file by name, the ground left out."""
    root = ET.parse(world).getroot()
    assert root.tag == 'sdf'
    assert root.find('world').get('name') == 'parts_check'
    found = {model.get('name'): model for model in root.findall('world/model')}
    assert found.pop('ground').findtext('static') == 'true'
    return found


def declared_mass(part):
    """Return the mass the part's macro states, read from its source."""
    text = (URDF_DIR / f'{part}.urdf.xacro').read_text()
    return float(re.search(r'<mass value="([^"]+)"', text).group(1))


def test_the_parts_named_by_a_folder_are_laid_out(tmp_path):
    """A folder's part files name the parts; each becomes a static model in a row."""
    folder = tmp_path / 'urdf'
    folder.mkdir()
    # Only the names are read: the macros are those of the installed catalog.
    for name in ('t200_thruster.urdf.xacro', 'ping_singlebeam.urdf.xacro',
                 # The probe harness and the library are not parts.
                 'part_probe.urdf.xacro', 'parts.xacro'):
        (folder / name).write_text('')
    world = tmp_path / 'worlds' / 'check.sdf'
    world.parent.mkdir()
    done = run('--urdf-dir', folder, '--out', world)
    assert done.returncode == 0, done.stderr
    # In alphabetical order from the left end of a row of five centred on x = 0.
    assert done.stdout == (
        'ping_singlebeam                    at (-3.2, +0.0)\n'
        't200_thruster                      at (-1.6, +0.0)\n'
        f'2 parts -> {world}\n')

    found = models(world)
    assert list(found) == ['ping_singlebeam', 't200_thruster']
    assert found['ping_singlebeam'].findtext('pose') == '-3.20 0.00 0.8 0 0 0'
    assert found['t200_thruster'].findtext('pose') == '-1.60 0.00 0.8 0 0 0'
    for part, model in found.items():
        # Static, so the part stays where it is put for the review.
        assert model.findtext('static') == 'true'
        # One link, named as the part, with the mass its macro states and
        # its collisions.
        link, = model.findall('link')
        assert link.get('name') == part
        assert float(link.findtext('inertial/mass')) == pytest.approx(declared_mass(part))
        assert link.findall('collision')
        # Its own mesh, turned upright for Gazebo: gltf_up:=z rolls a Y up
        # glTF a quarter turn.
        visual, = link.findall('visual')
        assert f'/models/{part}/' in visual.findtext('geometry/mesh/uri')
        assert visual.findtext('pose').split()[3] == '1.5708'

    # Gazebo's own reader accepts the world.
    check = subprocess.run(['gz', 'sdf', '-k', str(world)],
                           capture_output=True, text=True, timeout=60)
    assert check.returncode == 0, check.stderr
    assert check.stdout.strip() == 'Valid.'


def test_the_installed_catalog_is_laid_out_five_to_a_row(tmp_path):
    """With no folder given, every part of the installed package is in the world."""
    catalog = sorted(path.name[:-len('.urdf.xacro')] for path in URDF_DIR.glob('*.urdf.xacro'))
    catalog.remove('part_probe')
    # More than a row, or the wrap below would not be seen.
    assert len(catalog) > 5

    world = tmp_path / 'parts_check.sdf'
    done = run('--out', world)
    assert done.returncode == 0, done.stderr
    lines = done.stdout.splitlines()
    assert lines[-1] == f'{len(catalog)} parts -> {world}'
    assert [line.split()[0] for line in lines[:-1]] == catalog

    found = models(world)
    assert list(found) == catalog
    # A row runs from x = -3.2 to x = 3.2 in steps of 1.6; the sixth part
    # starts the next row, 1.6 further back.
    assert found[catalog[0]].findtext('pose') == '-3.20 0.00 0.8 0 0 0'
    assert found[catalog[4]].findtext('pose') == '3.20 0.00 0.8 0 0 0'
    assert found[catalog[5]].findtext('pose') == '-3.20 -1.60 0.8 0 0 0'
    assert lines[5] == f'{catalog[5]:34s} at (-3.2, -1.6)'
    for index, part in enumerate(catalog):
        x, y, z = (float(v) for v in found[part].findtext('pose').split()[:3])
        assert (x, y, z) == pytest.approx((1.6 * (index % 5) - 3.2, -1.6 * (index // 5), 0.8))
        assert found[part].findtext('static') == 'true'
        assert found[part].find('link').get('name') == part
    # No two parts share a place.
    assert len({model.findtext('pose') for model in found.values()}) == len(catalog)


def test_a_folder_without_parts_is_an_error(tmp_path):
    """Nothing to lay out: the tool names the folder and writes no world."""
    (tmp_path / 'part_probe.urdf.xacro').write_text('')
    world = tmp_path / 'check.sdf'
    done = run('--urdf-dir', tmp_path, '--out', world)
    assert done.returncode == 1
    assert done.stderr == f'no part macros in {tmp_path}\n'
    assert not world.exists()


def test_the_world_file_has_to_be_named(tmp_path):
    """Without --out there is nowhere to write."""
    done = run('--urdf-dir', tmp_path)
    assert done.returncode == 2
    assert 'the following arguments are required: --out' in done.stderr


def test_a_conversion_that_gives_no_model_is_told_apart(tmp_path, monkeypatch):
    """Should the SDF conversion hold no model, the error names the part and shows it."""
    def fake_run(command, **kwargs):
        # Stands in for xacro and for gz sdf: neither gives a model back.
        return subprocess.CompletedProcess(command, 0, stdout='<sdf version="1.12"/>\n')

    monkeypatch.setattr(parts_check_world.subprocess, 'run', fake_run)
    with pytest.raises(RuntimeError) as error:
        parts_check_world.part_model('ping_singlebeam', tmp_path)
    assert str(error.value) == ('ping_singlebeam: no model in converted SDF:\n'
                                '<sdf version="1.12"/>\n')
    # What went through the pipeline is left next to it for a look.
    assert (tmp_path / 'ping_singlebeam.urdf.xacro').read_text() == \
        parts_check_world.PROBE.format(part='ping_singlebeam')
