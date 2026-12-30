# Autopilot integration and control

This is a design reference: it records the choices behind running the simulated BlueBoat under ArduRover and the BlueROV2 under ArduSub, and why each was made, so that they can be followed or revisited. It is meant to evolve with the code. A pull request that changes one of these choices changes this page too.

Status: implemented for the BlueBoat and the standard BlueROV2. The closed-loop response has not been compared with logs from a real vehicle.

## Design goal

The objective of the integration is to provide a closed-loop response of the simulated vessel that is matched to the expected hardware, according to the manufacturer's specifications for a nominal vessel, while using the same SITL parameters deployed on nominal hardware. Therefore, we use a mix of methods to estimate the hydrodynamic parameters that are not easily measured directly: published specifications, open-loop tests and the closed-loop behavior.

The autopilot runs as software in the loop (SITL): the flight code of the real vehicle, built for the PC, with Gazebo in place of the water, the hull and the thrusters. [Autopilots in the loop](https://honurobotics.github.io/gz-maritime/lyrical/explanation/autopilots.html) introduces it.

The autopilot is one way to drive the vehicle. A ROS 2 controller or the gamepad teleop commands the same thrusters in the same way, and the default model needs no autopilot installed.

```{mermaid}
flowchart LR
  FW["ArduRover or ArduSub<br/>+ parameter file"] -- "servo outputs, PWM" --> AP["ArduPilotPlugin<br/>PWM to [-1, 1]"]
  AP -- "IMU, pose, velocity" --> FW
  CC["Custom controller<br/>or teleop"] -- "ROS 2" --> BR["ros_gz_bridge"]
  AP -- "/&lt;name&gt;/&lt;thruster&gt;/cmd" --> TH["Thruster plugin<br/>limits, deadband"]
  BR -- "same topic" --> TH
  TH --> F["Force on the propeller"]
```

## Connecting the autopilot

- **Thrusters take a normalized command in [-1, 1].** Every controller can produce it, and the thrust limits stay in the model. With newtons, which the first version used, each controller needed its own copy of the limits. PWM belongs to the link between an autopilot and an ESC, not to a thruster. ±1 is full command and not equal force, since a propeller makes less thrust astern.
- **The mapping is in the thruster plugin**, [`gz_thruster`](https://github.com/HonuRobotics/gz-maritime/tree/lyrical/gz_thruster), a fork of gz-sim's `Thruster` with one more input mode. A ROS 2 node in front of the stock plugin was turned down ([pull request 41](https://github.com/HonuRobotics/bluerobotics_models/pull/41)): `ArduPilotPlugin` publishes inside Gazebo and would bypass it, and a round trip through ROS 2 would break the lockstep with the autopilot. The fork is meant to go upstream once the mode stops changing ([gz-maritime issue 19](https://github.com/HonuRobotics/gz-maritime/issues/19)).
- **What is on the vehicle is a part, what is simulator behavior is composition, and what configures the autopilot is a parameter file.** So the IMU's location is a frame on the chassis, `ArduPilotPlugin` and its channel mapping are in `model.sdf.xacro`, and the gains are in `params/`.
- **The channel mapping is derived for the BlueROV2 and written out for the BlueBoat.** ArduSub assigns its outputs from the frame type. ArduRover takes them from its parameters, so the model and the parameter file have to agree, and no test compares them. The original intent was a key for each propeller in the vehicle config, which has not been done.
- **The autopilot variant is a second generated model**, such as `blueboat_with_ardupilot`, from the same source with a flag. A wrapper that includes the default model fails, because `<include merge="true">` does not nest. A key in the vehicle config would give one model per config, and both variants are wanted. The cost is that the variant exists only for each vehicle's default config.
- **The firmware is stock and pinned.** There is no fork, so the flight code in simulation is the flight code on the vehicle, and a change in behavior comes from a change here. The pins are in [Set up ArduPilot SITL](https://honurobotics.github.io/gz-maritime/lyrical/how-to/autopilot/ardupilot-setup.html).
- **ArduPilot is the supported autopilot, and PX4 is not designed out.** Both vehicles ship with ArduPilot, and Blue Robotics publishes parameters for both. A PX4 configuration would have to be invented, with no hardware to check it against. Nothing in the URDF belongs to an autopilot, so a contributed PX4 variant is possible.
- **The models in [SITL_Models](https://github.com/ArduPilot/SITL_Models) are a worked example, not the base.** Their meshes are heavy, and each is a single SDF model, where these vehicles are assembled from parts in a URDF that ROS and Gazebo share.

## Control layers

```{list-table}
:header-rows: 1
:width: 100%

* - Layer
  - BlueBoat, ArduRover
  - BlueROV2, ArduSub
* - Manual
  - `MANUAL`: sticks to thrusters
  - `MANUAL`: sticks to thrusters
* - Stabilization
  - `ACRO`: surge speed and yaw rate
  - `STABILIZE`: heading\
    `ALT_HOLD`: heading and depth
* - Waypoint guidance
  - `AUTO`
  - None
```

- **Layers are verified from the bottom up**, so that a poor mission points at the navigation settings only once the loops beneath it have passed.
- **The BlueROV2 has no waypoint missions.** They need a horizontal position, which underwater comes from a DVL or acoustic positioning, and the vehicle as configured has neither.
- **There is one mission**, a fixed lawnmower pattern from a fixed home, so that every run can be compared with the last.

## Estimating the hydrodynamic parameters

- **The autopilot's parameters are fixed.** They are Blue Robotics' published values, or ArduSub's defaults where none are published. One changed for simulation has a `DELTA` comment with its reason.
- **Mass and thrust are fixed.** They come from published data, and are not moved to improve a response.
- **Hydrodynamic drag is estimated by a mix of methods**, since it is not easily measured: published specifications, open-loop tests and the closed-loop response.

The mix depends on what is published for each vehicle:

- **BlueBoat.** Surge drag starts from the published top speed, and is reduced until the speed loop can hold that speed with thrust in reserve. No turn rate is published, so yaw drag starts from the autopilot's feedforward gain, and is adjusted until the boat holds the commanded turn rate.
- **BlueROV2.** Drag comes from published thrust and from top speeds, of which only surge is published. Open-loop tests on each axis and the closed-loop response in heading and depth then check it.

A response used to estimate a parameter cannot also confirm it. For the BlueBoat, that takes a measurement from a real vehicle.

The estimates and trials are in [BlueBoat: System identification](blueboat-parameters.md) and [BlueROV2: System identification](bluerov2-parameters.md).

## How it is checked

**The closed-loop response is checked by hand**, by following a page and comparing the response with its graphs or its table:

- Manual: [Drive the BlueBoat with ArduRover](https://honurobotics.github.io/gz-maritime/lyrical/tutorials/autopilot/blueboat-ardurover.html) and [Dive the BlueROV2 with ArduSub](https://honurobotics.github.io/gz-maritime/lyrical/tutorials/autopilot/bluerov2-ardusub.html)
- Stabilization: [BlueBoat: Tune ArduRover control](../how-to/tune-sitl-boat.md) and [BlueROV2: Tune ArduSub control](../how-to/tune-sitl-rov.md)
- Waypoint guidance: [Waypoint mission for BlueBoat](https://honurobotics.github.io/gz-maritime/lyrical/tutorials/autopilot/mission-blueboat.html)

**Automated tests cover what lies beneath it**: the generated models, the mission file, and the open-loop motion of each vehicle. The open-loop motion tests run locally and not in CI, because their results move with every change of drag. No automated test runs an autopilot. That was deferred until the behavior has been verified by hand and there is a tolerance to defend ([issue 81](https://github.com/HonuRobotics/bluerobotics_models/issues/81)).

## Out of scope

- **Waves, wind and current** in the autopilot worlds, which are flat water so that an odd response cannot be blamed on the sea.
- **Other autopilot modes**, such as `GUIDED` and `LOITER`, which use the same loops, and failsafes.
- **The BlueROV2 Heavy under ArduSub**, which needs its own parameters and checks ([issue 61](https://github.com/HonuRobotics/bluerobotics_models/issues/61)).
- **Thruster dynamics and thrust curves.** Thrust is linear in the command on each side of zero.
- **Arbitration between two controllers.** A thruster holds the last command it received.
- **ArduPilot's own ROS 2 interface** (AP_DDS), and hardware in the loop.

## Open questions

1. How closely should the response match, and in what? The manufacturer's specifications give top speeds and thrust, but no rise time, overshoot or tolerance. Logs from a real vehicle would.
2. What is the BlueBoat's turn rate at full differential thrust? A measurement would confirm the yaw drag independently of the autopilot's gain.
3. Which is right for the BlueBoat, the forward to reverse thrust ratio of 2.0 from the thruster data, or the 1.6 in `MOT_THST_ASYM`? The difference makes the boat creep ahead as it pivots.
4. Should the launch files and `configure_vehicle.py` offer the autopilot variant for any config?
5. Should a test compare the BlueBoat's channel mapping with its parameter file?
6. A topic override on a BlueROV2 thruster resolves differently for the autopilot and for the thruster, so ArduSub would command a topic nothing listens on. Should the two share one rule? The default config has no override.
7. When do Blue Robotics' sensor offsets for the BlueBoat go into the chassis ([issue 86](https://github.com/HonuRobotics/bluerobotics_models/issues/86))?
