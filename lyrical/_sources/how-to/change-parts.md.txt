# Change the fitted parts

Change which parts a vehicle carries by editing its config. The concepts (slots, defaults, free
placement) are explained in [BlueBoat configuration](../vehicles/blueboat/configuration.md);
the main keys, and a link to the full list, are in [Configuration keys](../reference/parts-catalog.md#configuration-keys).

Start from a copy of the shipped config:

```bash
cp $(ros2 pkg prefix --share blueboat_description)/config/blueboat.yaml my_vehicle.yaml
```

and try it without rebuilding: `ros2 launch blueboat_gazebo sim.launch.xml config_file:=$PWD/my_vehicle.yaml`.

The shipped config sets `slot_defaults: false`, so the vehicle is exactly its `parts:` list and each recipe below adds entries to it. With `slot_defaults: true` every unlisted slot fills with its default instead, and `type: none` is how a part is left off.

## Fit the Ping2 kit

The shipped config places the Ping without its bracket. Remove that entry first.

```yaml
parts:
  - {slot: ping_mount, type: blueboat_ping_singlebeam_mount}
  - {slot: ping, of: ping_mount, type: ping_singlebeam}
```

The Ping fills a slot of the bracket, so with `slot_defaults: false` it needs its own entry.

## Fit the other propellers

These replace the two propeller entries of the shipped config; a slot can be listed only once.

```yaml
parts:
  - {slot: prop_port, type: t200_prop_ccw}
  - {slot: prop_stbd, type: t200_prop_cw}
```

## Leave the Ping2 kit off

The shipped config has no bracket, only the Ping, placed on its own. Remove that entry to leave the Ping off.

With `slot_defaults: true`, remove it too, and leave the bracket's slot empty:

```yaml
parts:
  - {slot: ping_mount, type: none}
```

The bracket goes, and with it the Ping it carries: no sensor, no bridge
entry, no frame.

## Add the antenna mast or the payload bracket

```yaml
parts:
  - {slot: mast, type: blueboat_antenna_mast}
  - {slot: payload, type: blueboat_payload_bracket}
```

## Rename the Ping topics

In the shipped config, add `topic: sonar` to the existing Ping entry. With the Ping2 kit fitted:

```yaml
parts:
  - {slot: ping, of: ping_mount, type: ping_singlebeam, topic: sonar}
```

gives `/blueboat/sonar/range` on both sides (the namespace follows the
instance name, so a boat spawned as `boat_b` gets `/boat_b/sonar/range`);
`gz_topic` / `ros_topic` set one side only, a base starting with a slash is
used as given (`topic: /sonar` gives `/sonar/range`, whatever the instance),
`bridge: {...}` passes native ros_gz_bridge keys through.

## Add a part somewhere specific

```yaml
parts:
  - {type: surveyor_multibeam, name: multibeam, xyz: "0.35 0 -0.08", rpy: "0 0 0"}
  - {type: ping_singlebeam, name: bow_ping, xyz: "0.5 0 -0.05"}   # a second Ping, free placed
```

`xyz`/`rpy` are relative to `parent` (default `base_link`). The second Ping
gets its own sensor, frame `bow_ping_beam` and topic `/blueboat/bow_ping/range`.

## Declare your own mount point

```yaml
slots:
  - {of: base_link, name: camera, xyz: "0.45 0 0.2", rpy: "0 0 0", accepts: [surveyor_multibeam]}
parts:
  - {slot: camera, type: surveyor_multibeam, name: bow_sonar}
```

An ad hoc slot behaves like the parts' own: it becomes the frame
`base_link_camera`, `accepts` is checked, `default` is honored.

## See what you got

```bash
ros2 run blueboat_gazebo configure_vehicle.py --config my_vehicle.yaml --out-dir /tmp/boat
grep assembly_part /tmp/boat/blueboat.urdf
```

Every fitted part, defaults included, is one `<assembly_part>` line.
