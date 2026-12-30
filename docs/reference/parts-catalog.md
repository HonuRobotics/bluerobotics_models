# Parts catalog and slots

Every part is a macro in `bluerobotics_parts/urdf/parts.xacro`; type names
are the directory names in `bluerobotics_parts/models/`. The chassis are
parts too: an assembly is a chassis plus whatever its slots carry.

## Catalog

| `type` | Part | Product page | In simulation |
|--------|------|--------------|---------------|
| `blueboat_chassis` | BlueBoat hulls, crossbeams and both thruster bodies | [BlueBoat](https://bluerobotics.com/store/boat/blueboat-components-spares/blueboat-components/) | assembly root; displacement declared at the assembly |
| `bluerov2_chassis` | BlueROV2 standard hull (frame, tanks, foam) | [BlueROV2](https://bluerobotics.com/store/rov/bluerov2/) | assembly root; declares every slot including thruster bodies and propellers |
| `bluerov2_heavy_chassis` | BlueROV2 hull with the Heavy kit fitted (frame, tanks, foam, guards) | [Heavy kit](https://bluerobotics.com/store/rov/bluerov2-upgrade-kits/brov2-heavy-retrofit/) | as the standard chassis with eight thruster and body slots |
| `m200_weedless_prop_cw`, `m200_weedless_prop_ccw` | weedless propellers | [link](https://bluerobotics.com/store/thrusters/t100-t200-thrusters/weedless-propeller-set/) | default BlueBoat motor occupants, driven by the Thruster plugin |
| `t200_prop_cw`, `t200_prop_ccw` | standard T200 propellers | [link](https://bluerobotics.com/store/rov/bluerov2-components-spares/t200-thruster-brov2-spare-r1-vp/) | default ROV propellers; alternative BlueBoat motor occupants |
| `t200_thruster` | T200 thruster body | [link](https://bluerobotics.com/store/thrusters/t100-t200-thrusters/t200-thruster-r2-rp/) | default occupant of the ROV thruster body slots; the BlueBoat chassis already carries its bodies |
| `blueboat_flag` | flag | [components](https://bluerobotics.com/store/boat/blueboat-components-spares/blueboat-components/) | geometry |
| `blueboat_antenna_mast` | antenna and accessory mast | [link](https://bluerobotics.com/store/boat/blueboat-antenna-and-accessory-mast/) | geometry |
| `basestation_antenna` | BaseStation directional antenna kit | [link](https://bluerobotics.com/store/boat/blueboat-accessories/basestation-directional-antenna-kit/) | geometry |
| `blueboat_payload_bracket` | payload bracket | [link](https://bluerobotics.com/store/boat/blueboat-accessories/payload-bracket/) | geometry |
| `blueboat_ping_singlebeam_mount` | Ping2 integration kit bracket | [link](https://bluerobotics.com/store/boat/blueboat-accessories/blueboat-ping2-integration-kit/) | geometry; declares the `ping` slot |
| `ping_singlebeam` | Ping2 echosounder | [link](https://bluerobotics.com/store/sonars/echosounders/ping-sonar-r2-rp/) | single beam range sensor at its `beam` frame |
| `ping360` | Ping360 scanning sonar | [link](https://bluerobotics.com/store/sonars/imaging-sonars/ping360-sonar-r1-rp/) | planar scanning sensor |
| `dvl_a50` | Water Linked DVL A50 | [link](https://bluerobotics.com/store/the-reef/dvl-a50/) | native DVL sensor; needs `gz-sim-dvl-system` in the world |
| `explorehd_camera` | exploreHD underwater camera | [link](https://bluerobotics.com/store/sensors-cameras/cameras/deepwater-exploration-explorehd-usb-camera/) | camera sensor |
| `marinesitu_c3` | MarineSitu C3 stereo camera | [link](https://bluerobotics.com/store/the-reef/marinesitu-c3-stereo-camera/) | rgbd sensor; placeholder geometry |
| `newton_gripper` | Newton gripper | [link](https://bluerobotics.com/store/thrusters/grippers/newton-gripper-asm-r2-rp/) | one DOF claw with a position controller; placeholder geometry |
| `sediment_sampler` | Newton sediment sampler attachment | [link](https://bluerobotics.com/store/thrusters/grippers/newton-sediment-sampler-attachment/) | one DOF claw with a position controller |
| `payload_skid` | BlueROV2 payload skid | [link](https://bluerobotics.com/store/rov/bluerov2-accessories/brov-payload-skid/) | geometry |
| `roof_rack` | ROV roof rack | [link](https://bluerobotics.com/store/rov/bluerov2-accessories/rov-roof-rack/) | geometry |
| `omniscan_450_sidescan` | Cerulean Omniscan 450 side scan sonar | [link](https://bluerobotics.com/store/the-reef/cerulean-sidescan-sonar/) | gz_sonar sidescan sensor on each side (`port`, `stbd` frames) |
| `surveyor_multibeam` | Cerulean Surveyor 240-16 multibeam | [link](https://bluerobotics.com/store/sonars/echosounders/cerulean-surveyor-240-16-multibeam-echosounder/) | gz_sonar profiling sensor at its `beam` frame |
| `sonoptix_echo_multibeam` | Sonoptix ECHO imaging sonar | [link](https://bluerobotics.com/store/sonars/imaging-sonars/sonoptix-echo/) | gz_sonar imaging sensor |

Parts whose final mesh has not been delivered yet use placeholder geometry.
The BlueROV2 sensor parts (`explorehd_camera`, `ping360`, `dvl_a50`, `sonoptix_echo_multibeam`) carry no visual for now: accessory visuals are out of scope, and each sensor works from its part's frame.

## Slots

Each slot is a TF frame named `<instance>_<slot>`; the occupant is named
after the slot by default.

The types a slot accepts, its default and its pose are declared by the part that carries it, in the part's source, `bluerobotics_parts/urdf/<part>.urdf.xacro`.

### BlueBoat chassis

[`blueboat_chassis.urdf.xacro`](https://github.com/HonuRobotics/bluerobotics_models/blob/lyrical/bluerobotics_parts/urdf/blueboat_chassis.urdf.xacro) lists the slots: the two propellers, the flag, the antenna mast, the payload bracket and the Ping2 kit's bracket. The bracket, [`blueboat_ping_singlebeam_mount`](https://github.com/HonuRobotics/bluerobotics_models/blob/lyrical/bluerobotics_parts/urdf/blueboat_ping_singlebeam_mount.urdf.xacro), carries the Ping in its own `ping` slot.

### BlueROV2 chassis

[`bluerov2_chassis.urdf.xacro`](https://github.com/HonuRobotics/bluerobotics_models/blob/lyrical/bluerobotics_parts/urdf/bluerov2_chassis.urdf.xacro) lists the slots: the propellers (`thruster_1` and up) and their T200 bodies (`thruster_body_1` and up), the camera, the scanning sonar, the DVL, a gripper, the payload skid and the roof rack. [`bluerov2_heavy_chassis.urdf.xacro`](https://github.com/HonuRobotics/bluerobotics_models/blob/lyrical/bluerobotics_parts/urdf/bluerov2_heavy_chassis.urdf.xacro) has eight thruster and body slots, and the same accessory slots.

## Configuration keys

The vehicle config (`<vehicle>_description/config/<vehicle>.yaml`, or any
file passed as `config_file:=`) is one YAML document, identical in shape
for both vehicles. The BlueBoat's, in short:

```yaml
topic_namespace: blueboat
base: {type: blueboat_chassis, name: base_link}
slot_defaults: false
parts:
  - {slot: prop_port, type: m200_weedless_prop_ccw}
  - {slot: prop_stbd, type: m200_weedless_prop_cw}
  - {type: ping_singlebeam, name: ping, xyz: "0 -0.259 0", rpy: "0 0 0"}
```

- `topic_namespace`: the prefix of every part topic, `/<topic_namespace>/<part name>/...`. The launch sets it to the instance's `name`.
- `base`: the root part, which is the chassis.
- `slot_defaults`: `false` leaves every slot without an entry empty, so `parts` lists every fitted part.
- `parts`: the fitted parts. An entry with `slot` is a **slot entry**, which fits a type in a slot (`type: none` leaves it empty). An entry without one is a **free placement**, which puts a part at a pose (`xyz`, `rpy`) on a parent link.
- `of`, in a slot entry: the instance that carries the slot, when it is not the base. It is not `on`, which YAML reads as `true`.
- `topic`, in an entry for a part with topics: renames its topics.

Every key, including those for joints, collision, the bridge and ad hoc slots, is documented in the source, in [`assembly.xacro`](https://github.com/HonuRobotics/bluerobotics_models/blob/lyrical/bluerobotics_parts/urdf/assembly.xacro). The keys of the displacement blocks, `hull_displacement` on the BlueBoat and `buoyancy` on the BlueROV2, are in [`blueboat.yaml`](https://github.com/HonuRobotics/bluerobotics_models/blob/lyrical/blueboat_description/config/blueboat.yaml) and [`bluerov2.yaml`](https://github.com/HonuRobotics/bluerobotics_models/blob/lyrical/bluerov2_description/config/bluerov2.yaml).

Resolution rules, including how defaults fill, are in
[Slots and assembly](../design/slots.md). Errors name the problem and fail
the build or launch; an unknown key is reported as a typo.

## Frames

Published as TF by `robot_state_publisher` from the generated URDF. The
frames follow the fitted parts, with the same naming patterns on both vehicles:

| Pattern | Kind | Meaning |
|---|---|---|
| `base_link` | root link | the chassis part: origin at the chassis's datum (the BlueBoat's at the mesh centroid, so it floats with its origin at the waterline; the BlueROV2's at the center of the frame's footprint on its bottom plane), x forward, y left, z up ([REP 103](https://www.ros.org/reps/rep-0103.html)) |
| `<instance>` | link | one frame per fitted part, named after its slot or its `name` (`prop_port`, `thruster_1`, `ping`, `camera`); spinning parts sit on their continuous joint `<instance>_joint` |
| `<parent>_<slot>` | massless link | one per slot a part declares, whether filled or not (`base_link_prop_port`, `base_link_camera`, `ping_mount_ping`) |
| `<instance>_<frame>` | massless link | frames the part itself declares (`ping_beam`, the transducer face); sensor messages carry them as `frame_id`, resolved by TF |

The displacement volume is not in the URDF or TF: each Gazebo package adds
it to the composed model as a dedicated link (`hull_displacement` on the
boat, `buoyancy_displacement` on the ROV). In Gazebo every fixed joint is
lumped into `base_link`; the names survive as SDF frames, which is how
sensors are placed. See
[Gazebo composition](../design/gazebo-composition.md).
