# Configuration

The vehicle config (`bluerov2_description/config/bluerov2.yaml`, or any file passed as `config_file:=`) lists the fitted parts. The shipped config sets `slot_defaults: false` and fits the chassis, its six propellers and their T200 bodies, and the exploreHD camera. With `slot_defaults: true`, or the key left out, every slot fills itself with its default, and the config states differences only.

## Variants

The vehicle comes in two variants. The **standard** BlueROV2 carries six
thrusters: four vectored horizontals and two verticals. The **Heavy**
carries eight: the same horizontals plus four corner verticals, which add
roll and pitch authority and more lift for payload. The variant is picked
by the base part:

```yaml
base: {type: bluerov2_chassis, name: base_link}        # standard
base: {type: bluerov2_heavy_chassis, name: base_link}  # heavy
```

Both variants ship ready to run. `bluerov2.yaml` is the standard vehicle and
`bluerov2_heavy.yaml` the Heavy, the same vehicle on the heavy chassis with
its eight thrusters and a wider buoyancy footprint.
Each one is built into a Gazebo model, `model://bluerov2` and
`model://bluerov2_heavy`. To launch the Heavy:

```bash
ros2 launch bluerov2_gazebo sim.launch.xml \
  config_file:=$(ros2 pkg prefix --share bluerov2_description)/config/bluerov2_heavy.yaml
```

On the heavy hull, thruster_5 to thruster_8 are the corner verticals: front
right, front left, rear right and rear left.

## Buoyancy

A real vehicle is trimmed with foam and ballast to float slightly
positive, so a dead vehicle surfaces on its own. The config declares that
trim directly instead of asking you to tune volumes:

```yaml
buoyancy: {net_buoyancy: 0.0, cob_offset: "0 0 0.046", cob_frame: com, fluid_density: 1025.0, footprint: "0.457 0.338"}
```

- `net_buoyancy`: kilograms of lift beyond neutral (positive floats up). The shipped config is neutral, so the vehicle holds whatever depth it is spawned at; set it a little positive to model a real trim that surfaces a dead vehicle.
- `cob_offset` and `cob_frame`: where the center of buoyancy sits,
  relative to the assembly's center of mass (`com`) or to `base_link`;
  keeping it above the center of mass is what makes the vehicle passively
  stable in roll and pitch.
- `fluid_density`: must match the density of the water in the world.

Every key is documented in the source, in [`bluerov2.yaml`](https://github.com/HonuRobotics/bluerobotics_models/blob/lyrical/bluerov2_description/config/bluerov2.yaml).

The Gazebo composition realizes the declaration as a dedicated
displacement volume solved from the assembled mass, so the declared trim
holds when the config changes ([Buoyancy](../../design/buoyancy.md)).

## Payload

Everything else is payload: sensors and actuators fitted into slots, one
config entry each. The fitted options and their topics live in
[Sensors](sensors.md) and [Actuators](actuators.md). For example, the DVL and the scanning sonar:

```yaml
parts:
  - {slot: dvl, type: dvl_a50}
  - {slot: sonar, type: ping360}
```

The chassis has slots for the propellers (`thruster_1` and up) and the T200 bodies (`thruster_body_1` and up), the camera (`camera`), the scanning sonar (`sonar`), the DVL (`dvl`), a gripper (`gripper`), the payload skid (`payload`) and the roof rack (`rack`). The types each slot accepts and its default are documented in the source, in [`bluerov2_chassis.urdf.xacro`](https://github.com/HonuRobotics/bluerobotics_models/blob/lyrical/bluerobotics_parts/urdf/bluerov2_chassis.urdf.xacro) and [`bluerov2_heavy_chassis.urdf.xacro`](https://github.com/HonuRobotics/bluerobotics_models/blob/lyrical/bluerobotics_parts/urdf/bluerov2_heavy_chassis.urdf.xacro).

Subsea manipulation is out of scope for now, so the `gripper` slot stays empty.

Slot entries, free placements, ad hoc slots and topic overrides follow
the same schema as the BlueBoat
([Configuration keys](../../reference/parts-catalog.md#configuration-keys)); the instance key is
`of:`, not `on:`. Mistakes fail the build or the launch with a message
naming the problem.
