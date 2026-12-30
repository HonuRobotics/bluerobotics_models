# Configuration

The vehicle config (`blueboat_description/config/blueboat.yaml`, or any file passed as `config_file:=`) lists the fitted parts. The shipped config sets `slot_defaults: false` and fits the chassis, its two propellers and the Ping2 echosounder, free placed where the Ping2 kit puts it, without the bracket. With `slot_defaults: true`, or the key left out, every slot fills itself with its default, and the config states differences only.

## Hull displacement

The boat floats on graded buoyancy acting on a declared displacement,
not on the meshes: the config states two box pontoons, which the Gazebo composition
realizes as a dedicated displacement link.

```yaml
hull_displacement: {length: 1.05, width: 0.18, height: 0.18, x: 0.027, y: 0.361, z: 0.059, segments: 6}
```

- `length`, `width` and `height` size each pontoon, and `x`, `y` and `z` place them.
- `segments` splits each pontoon along its length, which models a pitched waterplane.

The boat self settles to a draft of roughly `mass / (water_density * 2 * length * width)`
([Buoyancy](../../design/buoyancy.md)). Every key is documented in the source, in [`blueboat.yaml`](https://github.com/HonuRobotics/bluerobotics_models/blob/lyrical/blueboat_description/config/blueboat.yaml).

## Payload

Everything else is payload: sensors and actuators fitted into slots, one
config entry each. The fitted options and their topics live in
[Sensors](sensors.md) and [Actuators](actuators.md). For example, the antenna mast and the payload bracket:

```yaml
parts:
  - {slot: mast, type: blueboat_antenna_mast}
  - {slot: payload, type: blueboat_payload_bracket}
```

The chassis has slots for the propellers (`prop_port`, `prop_stbd`), the flag (`flag`), the antenna mast (`mast`), the payload bracket (`payload`) and the Ping2 kit's bracket (`ping_mount`), which carries the Ping in a slot of its own (`ping`). The types each slot accepts and its default are documented in the source, in [`blueboat_chassis.urdf.xacro`](https://github.com/HonuRobotics/bluerobotics_models/blob/lyrical/bluerobotics_parts/urdf/blueboat_chassis.urdf.xacro).

Slot entries, free placements, ad hoc slots and topic overrides are
described in the [Configuration keys](../../reference/parts-catalog.md#configuration-keys) and
walked through in [Change the fitted parts](../../how-to/change-parts.md); the
instance key is `of:`, not `on:`. Mistakes fail the build or the launch
with a message naming the problem.
