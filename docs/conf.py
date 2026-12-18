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

project = 'BlueRobotics Models'
copyright = 'Honu Robotics'  # noqa: A001 Sphinx requires this name
html_show_sphinx = False
author = 'Honu Robotics'

extensions = ['sphinx_honu']

# Anchors for headings down to ###, so a page can link to a section
# (`page.md#section-title`) in a way GitHub renders too.
myst_heading_anchors = 3
honu_github = ('HonuRobotics', 'bluerobotics_models')

# Old paths of pages moved in the documentation refactor (docs/reference/design/documentation/design.md
# in gz-maritime), so published links keep working. Entries for later moves
# are optional while the project is in active development.
redirects = {
    'developers/add-part': '../contributing/add-part.html',
    'developers/add-sensor-part': '../contributing/add-sensor-part.html',
    'developers/binary-install': '../design/binary-install.html',
    'developers/contributing': '../contributing/index.html',
    'developers/design/architecture': '../../design/architecture.html',
    'developers/design/buoyancy': '../../design/buoyancy.html',
    'developers/design/gazebo-composition': '../../design/gazebo-composition.html',
    'developers/design/index': '../../design/index.html',
    'developers/design/parts': '../../design/parts.html',
    'developers/design/slots': '../../design/slots.html',
    'developers/index': '../design/index.html',
    'developers/specs/SITL_SPEC': '../../design/specs/SITL_SPEC.html',
    'developers/specs/SITL_SPEC_CONTEXT': '../../design/specs/SITL_SPEC_CONTEXT.html',
    'quickstarts/ardupilot-setup': 'https://honurobotics.github.io/gz-maritime/lyrical/tutorials/autopilot/ardupilot-setup.html',
    'quickstarts/first-simulation': 'https://honurobotics.github.io/gz-maritime/lyrical/tutorials/first-simulation.html',
    'quickstarts/index': 'https://honurobotics.github.io/gz-maritime/lyrical/tutorials/index.html',
    'quickstarts/setup': 'https://honurobotics.github.io/gz-maritime/lyrical/tutorials/setup.html',
    'quickstarts/sitl-blueboat': 'https://honurobotics.github.io/gz-maritime/lyrical/tutorials/autopilot/blueboat-ardurover.html',
    'quickstarts/sitl-bluerov2': 'https://honurobotics.github.io/gz-maritime/lyrical/tutorials/autopilot/bluerov2-ardusub.html',
    'vehicles/blueboat/parameters': '../../design/blueboat-parameters.html',
    'vehicles/blueboat/visual_asset_commission': '../../design/blueboat-visual-asset-commission.html',
    'vehicles/bluerov2/parameters': '../../design/bluerov2-parameters.html',
    'walkthroughs/change-parts': '../how-to/change-parts.html',
    'walkthroughs/index': '../how-to/index.html',
    'walkthroughs/mission-sitl-boat': 'https://honurobotics.github.io/gz-maritime/lyrical/tutorials/autopilot/mission-blueboat.html',
    'walkthroughs/namespaces': 'https://honurobotics.github.io/gz-maritime/lyrical/tutorials/worlds/several-vehicles.html',
    'walkthroughs/own-world': 'https://honurobotics.github.io/gz-maritime/lyrical/how-to/own-world.html',
    'walkthroughs/teleop': '../how-to/teleop.html',
    'walkthroughs/troubleshooting': 'https://honurobotics.github.io/gz-maritime/lyrical/how-to/troubleshooting.html',
    'walkthroughs/tune-sitl-boat': '../how-to/tune-sitl-boat.html',
    'walkthroughs/tune-sitl-rov': '../how-to/tune-sitl-rov.html',
}
