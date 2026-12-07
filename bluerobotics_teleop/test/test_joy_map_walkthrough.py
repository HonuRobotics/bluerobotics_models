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
The joy_map walkthrough, screen by screen, with a scripted pad and keyboard.

The baseline, each mapping step and the summary run against a fake curses
window: the script says which keys are typed and how the pad moves, and the
tests read what the user would see and what gets saved.
"""

import dataclasses

from bluerobotics_teleop.joy_map_node import (
    all_steps, Baseline, capture_baseline, conflicts_with, detect_input,
    map_step, MappingResult, run_curses, save_configs, show_summary)
from conftest import (
    CONFIG, F310_WALK, pad, PAD_FILES, pad_mapping, Screen, shows, walk_script)
import pytest

SHIPPED = CONFIG / 'pad'

# An F310 nobody touches, with no noise on its axes.
REST = Baseline(axes=[0.0] * 8, buttons=[0] * 11, noise=[0.0] * 8)
DEADMAN, FORWARD, YAW, SWAY, HEAVE, EPA_UP, EPA_DOWN = range(7)


def fresh_steps(*results):
    """Return the steps of a new walk, the first ones already mapped."""
    steps = [dataclasses.replace(step, result=None) for step in all_steps()]
    for step, result in zip(steps, results):
        step.result = result
    return steps


class PadBuffer:
    """Stands in for the node: the latest Joy message, until cleared."""

    def __init__(self):
        self.latest = None

    def feed(self, msg):
        self.latest = msg

    def get_latest(self):
        return self.latest

    def clear_latest(self):
        self.latest = None


def baseline_of(events, **kwargs):
    """Run the baseline screen over `events`; return (baseline, screen)."""
    node = PadBuffer()
    screen = Screen(events, feed=node.feed)
    return capture_baseline(screen, node, fresh_steps(), **kwargs), screen


def step_of(events, index, *earlier):
    """Run one mapping step over `events`; return (result, steps)."""
    node = PadBuffer()
    steps = fresh_steps(*earlier)
    return map_step(Screen(events, feed=node.feed), node, REST, steps, index), steps


@pytest.fixture(autouse=True)
def no_terminal(naps):
    """Every test here runs without a terminal and without waiting."""


def test_the_baseline_starts_on_enter_and_averages_the_resting_pad():
    """A trigger resting at 1 and a jittery stick: mean, worst deviation."""
    samples = [pad(axes={0: 0.0, 2: 1.0}), pad(axes={0: 0.2, 2: 1.0}),
               pad(axes={0: 0.0, 2: 1.0}), pad(buttons=(3,), axes={0: 0.2, 2: 1.0})]
    baseline, screen = baseline_of(
        [shows('Baseline'), shows('Back switch on X'), shows('Mode LED off'),
         shows('Press ENTER when ready, or Q to quit.'), '\n',
         shows('DO NOT TOUCH ANY CONTROLS.'), samples[0], samples[1],
         shows('Samples: 2/4'), samples[2], samples[3]],
        n_samples=4)
    assert baseline.axes == pytest.approx([0.1, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0])
    assert baseline.noise == pytest.approx([0.1, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
    assert baseline.buttons == pad(buttons=(3,)).buttons.tolist()
    assert 'Samples: 4/4' in screen.text()


def test_a_baseline_sample_is_a_new_message_each_time():
    """One message is one sample, however long the capture polls it."""
    baseline, screen = baseline_of(
        ['\n', pad(), None, None, None, shows('Samples: 1/3'), 'q'], n_samples=3)
    assert baseline is None


def test_q_leaves_the_baseline_before_it_starts():
    baseline, _ = baseline_of([pad(), 'q'])
    assert baseline is None


def test_a_silent_pad_ends_the_baseline_with_a_hint(naps):
    """No Joy message for the whole timeout: say why, pause, give up."""
    baseline, screen = baseline_of(['\n'], timeout_sec=1.0)
    assert baseline is None
    assert 'No Joy messages! Is joy_node running?' in screen.text()
    assert naps[-1] == 3000


def test_a_pressed_button_is_detected():
    result = detect_input(pad(buttons=(5,)), REST, all_steps()[DEADMAN])
    assert result == MappingResult('button', 5)


def test_a_button_held_since_the_baseline_is_not_a_press():
    held = dataclasses.replace(REST, buttons=pad(buttons=(5,)).buttons.tolist())
    assert detect_input(pad(buttons=(5,)), held, all_steps()[DEADMAN]) is None
    assert detect_input(pad(buttons=(5, 2)), held, all_steps()[DEADMAN]) == (
        MappingResult('button', 2))


@pytest.mark.parametrize('value,expected', [
    (1.0, MappingResult('axis', 4, 1.0)),
    (-1.0, MappingResult('axis', 4, -1.0)),
    (0.6, MappingResult('axis', 4, 1.0)),
    (0.45, None),    # short of half way is not a push
    (-0.4, None),
])
def test_a_stick_pushed_past_half_way_is_detected_with_its_direction(value, expected):
    assert detect_input(pad(axes={4: value}), REST, all_steps()[FORWARD]) == expected


def test_a_push_is_measured_from_where_the_axis_rests():
    """A trigger rests at 1 on an F310: resting is no push, pulling is."""
    trigger = dataclasses.replace(REST, axes=[0.0, 0.0, 1.0] + [0.0] * 5)
    step = all_steps()[FORWARD]
    assert detect_input(pad(axes={2: 1.0}), trigger, step) is None
    assert detect_input(pad(axes={2: -1.0}), trigger, step) == (
        MappingResult('axis', 2, -1.0))


def test_a_noisy_axis_needs_a_push_beyond_three_times_its_noise():
    noisy = dataclasses.replace(REST, noise=[0.0, 0.3] + [0.0] * 6)
    step = all_steps()[FORWARD]
    assert detect_input(pad(axes={1: 0.8}), noisy, step) is None
    assert detect_input(pad(axes={1: 1.0}), noisy, step) == (
        MappingResult('axis', 1, 1.0))


def test_two_controls_at_once_are_not_guessed_between():
    steps = all_steps()
    for step in (steps[DEADMAN], steps[FORWARD]):
        assert detect_input(pad(buttons=(4, 5)), REST, step) is None
        assert detect_input(pad(axes={0: 1.0, 1: 1.0}), REST, step) is None


def test_a_button_and_a_stick_together_go_to_what_the_step_asks_for():
    both = pad(buttons=(5,), axes={4: 1.0})
    assert detect_input(both, REST, all_steps()[DEADMAN]) == MappingResult('button', 5)
    assert detect_input(both, REST, all_steps()[FORWARD]) == (
        MappingResult('axis', 4, 1.0))


def test_a_step_accepts_the_other_kind_of_control_when_it_is_alone():
    """The D pad is an axis on some pads, a stick click a button on others."""
    assert detect_input(pad(axes={7: 1.0}), REST, all_steps()[EPA_UP]) == (
        MappingResult('axis', 7, 1.0))
    assert detect_input(pad(buttons=(9,)), REST, all_steps()[FORWARD]) == (
        MappingResult('button', 9))


def test_controls_the_baseline_never_saw_are_ignored():
    """A pad reporting more axes or buttons mid walk is not trusted."""
    short = Baseline(axes=[0.0] * 2, buttons=[0] * 2, noise=[0.0] * 2)
    assert detect_input(pad(buttons=(5,), axes={4: 1.0}), short,
                        all_steps()[DEADMAN]) is None


def test_an_input_conflicts_with_the_earlier_step_that_took_it():
    steps = fresh_steps(MappingResult('button', 5), MappingResult('axis', 4, 1.0))
    assert conflicts_with(steps, MappingResult('button', 5), YAW) == 'Deadman'
    assert conflicts_with(steps, MappingResult('axis', 4, 1.0), YAW) == 'Forward'


def test_what_does_not_conflict():
    """Another control, the other direction of an axis, a later step."""
    steps = fresh_steps(MappingResult('button', 5), MappingResult('axis', 4, 1.0),
                        None, MappingResult('axis', 3, 1.0))
    assert conflicts_with(steps, MappingResult('button', 4), HEAVE) is None
    assert conflicts_with(steps, MappingResult('axis', 5, 1.0), HEAVE) is None
    assert conflicts_with(steps, MappingResult('axis', 4, -1.0), HEAVE) is None
    assert conflicts_with(steps, MappingResult('axis', 3, 1.0), SWAY) is None


def test_a_step_takes_the_touched_control_once_enter_confirms_it():
    result, steps = step_of(
        [shows('Step 1/7'), shows('>> Press the button for DEADMAN SWITCH'),
         shows('[recommended: RB]'), shows('Waiting for input...'),
         shows('[Q] Quit  [R] Redo'),
         pad(buttons=(5,)), shows('Detected: Button 5'),
         shows('ENTER to confirm, R to redo'),
         shows('Btns: [0 0 0 0 0 1 0 0 0 0 0]'),
         shows('Axes: [+0.0 +0.0 +0.0 +0.0 +0.0 +0.0 +0.0 +0.0]'), '\n'],
        DEADMAN)
    assert result == MappingResult('button', 5)
    assert steps[DEADMAN].result == result


def test_a_detected_control_stays_until_confirmed_or_redone():
    """Letting go, or touching something else, does not change the pick."""
    result, _ = step_of(
        [pad(axes={4: 1.0}), shows('Detected: Axis 4 (+)'), pad(),
         pad(axes={0: -1.0}), shows('Detected: Axis 4 (+)'), '\n'], FORWARD)
    assert result == MappingResult('axis', 4, 1.0)


def test_enter_confirms_nothing_before_a_control_is_detected():
    result, _ = step_of(
        ['\n', shows('Waiting for input...'), pad(axes={0: -1.0}),
         shows('Detected: Axis 0 (-)'), '\n'], YAW)
    assert result == MappingResult('axis', 0, -1.0)


def test_r_drops_the_detected_control_and_waits_for_another():
    result, _ = step_of(
        [pad(buttons=(2,)), shows('Detected: Button 2'), pad(), 'r',
         shows('Waiting for input...'), '\n',
         pad(buttons=(5,)), shows('Detected: Button 5'), '\n'], DEADMAN)
    assert result == MappingResult('button', 5)


def test_q_abandons_a_step_without_mapping_it():
    result, steps = step_of([pad(buttons=(5,)), shows('Detected: Button 5'), 'q'],
                            DEADMAN)
    assert result is None
    assert steps[DEADMAN].result is None


def test_a_control_an_earlier_step_took_is_refused():
    """Double assignments are named and cannot be confirmed."""
    result, _ = step_of(
        [shows('Step 2/7'), pad(buttons=(5,)),
         shows('Conflict: Button 5 already used by Deadman'),
         shows('Try a different input, or Q to quit'), '\n', None,
         pad(axes={4: 1.0}), shows('Detected: Axis 4 (+)'), '\n'],
        FORWARD, MappingResult('button', 5))
    assert result == MappingResult('axis', 4, 1.0)


def test_a_detection_after_a_conflict_replaces_the_conflict_message():
    """Nothing of the refusal is left next to the control that is accepted."""
    def clean(screen):
        assert screen.row(6).strip() == 'Detected: Button 9'
        assert screen.row(7).strip() == 'ENTER to confirm, R to redo'

    step_of([pad(axes={4: 1.0}), shows('Conflict: Axis 4 (+) already used by Forward'),
             pad(buttons=(9,)), clean, '\n'],
            YAW, MappingResult('button', 5), MappingResult('axis', 4, 1.0))


def test_both_directions_of_one_axis_serve_two_steps():
    """The D pad hat: up for EPA+, down for EPA-, on the same axis."""
    earlier = [MappingResult('button', 5)] + [None] * 4 + [MappingResult('axis', 7, 1.0)]
    result, _ = step_of(
        [pad(axes={7: 1.0}), shows('Conflict: Axis 7 (+) already used by EPA+'),
         pad(axes={7: -1.0}), shows('Detected: Axis 7 (-)'), '\n'],
        EPA_DOWN, *earlier)
    assert result == MappingResult('axis', 7, -1.0)


def test_a_stick_step_landing_on_the_d_pad_warns_about_the_mode_led():
    """The pick can still be kept: the warning asks, it does not refuse."""
    result, _ = step_of(
        [pad(axes={7: 1.0}),
         shows('Axis 7 (+) is the D pad (Mode LED on?): ENTER to keep, R to redo'),
         '\n'], FORWARD)
    assert result == MappingResult('axis', 7, 1.0)


def test_the_summary_lists_every_step_and_asks_to_save(tmp_path):
    steps = fresh_steps(MappingResult('button', 5), MappingResult('axis', 4, -1.0))
    screen = Screen(
        [shows('MAPPING COMPLETE'), shows('Deadman       Button 5'),
         shows('Forward       Axis 4 (-)'), shows('Yaw           SKIPPED'),
         shows(f'Output: {tmp_path}/'), shows('joystick.config.yaml'),
         shows('twist_to_thrust.yaml'),
         shows('[S] Save   [Q] Quit without saving'), '\n', 'r', 's'],
        cols=200)
    assert show_summary(screen, steps, str(tmp_path)) is True
    assert show_summary(Screen(['q']), steps, str(tmp_path)) is False


def test_walking_the_recommended_f310_controls_saves_the_shipped_mapping(tmp_path):
    """The defaults in config/pad are what the walkthrough itself writes."""
    node = PadBuffer()
    target = tmp_path / 'bluerobotics_teleop' / 'pad'
    screen = Screen(walk_script() + [shows('MAPPING COMPLETE'), 's'], feed=node.feed)
    assert run_curses(screen, node, fresh_steps(), str(target)) is True
    assert pad_mapping(target) == pad_mapping(SHIPPED)


@pytest.mark.parametrize('events', [
    ['q'],                                            # at the checklist
    walk_script(F310_WALK[:3])[:-1] + ['q'],          # with the yaw detected
    walk_script() + ['q'],                            # at the summary
])
def test_quitting_anywhere_saves_nothing(tmp_path, events):
    node = PadBuffer()
    target = tmp_path / 'pad'
    screen = Screen(events, feed=node.feed)
    assert run_curses(screen, node, fresh_steps(), str(target)) is False
    assert not target.exists()


def test_the_saved_files_carry_each_control_and_its_direction(tmp_path):
    """Indices and signs go to teleop_twist_joy, deadman and EPA to the mixer."""
    steps = fresh_steps(
        MappingResult('button', 0), MappingResult('axis', 1, -1.0),
        MappingResult('axis', 2, 1.0), MappingResult('axis', 3, -1.0),
        MappingResult('axis', 5, 1.0),
        MappingResult('button', 3), MappingResult('axis', 6, -1.0))
    paths = save_configs(steps, str(tmp_path))
    assert paths == tuple(str(tmp_path / name) for name in PAD_FILES)
    params = pad_mapping(tmp_path)
    assert params['joystick.config.yaml'] == {
        'axis_linear': {'x': 1, 'y': 3, 'z': 5},
        'scale_linear': {'x': -1.0, 'y': -1.0, 'z': 1.0},
        'axis_angular': {'yaw': 2},
        'scale_angular': {'yaw': 1.0},
        'enable_button': 0,
        'enable_turbo_button': -1,
    }
    # One EPA click on a button and the other on an axis: the axis carries
    # both directions, the button only its own.
    assert params['twist_to_thrust.yaml'] == {
        'cmd_timeout_sec': 0.5, 'btn_deadman': 0, 'axis_epa': 6,
        'btn_epa_up': 3, 'btn_epa_down': -1, 'epa_initial': 0.2, 'epa_step': 0.1}


def test_steps_left_unmapped_fall_back_to_the_f310_controls(tmp_path):
    """Sway and heave are left out; the rest takes the shipped indices."""
    save_configs(fresh_steps(), str(tmp_path))
    params, shipped = pad_mapping(tmp_path), pad_mapping(SHIPPED)
    sticks, shipped_sticks = (p['joystick.config.yaml'] for p in (params, shipped))
    assert sticks['axis_linear'] == {'x': shipped_sticks['axis_linear']['x']}
    assert sticks['scale_linear'] == {'x': 1.0}
    assert sticks['axis_angular'] == shipped_sticks['axis_angular']
    assert sticks['enable_button'] == shipped_sticks['enable_button']
    assert params['twist_to_thrust.yaml'] == {
        **shipped['twist_to_thrust.yaml'], 'axis_epa': -1}
