# Launch and worlds

```bash
ros2 launch bluerov2_gazebo sim.launch.xml
```

Launches the vehicle in its default configuration: every artifact of the
full simulation is generated at start (URDF, composed model, bridge
config, into a directory under `$ROS_HOME`), the model is spawned as
`bluerov2` into the pool world and the ROS bridge comes up with it.

The Heavy ships as a second config; pass it to run the eight thruster
vehicle:

```bash
ros2 launch bluerov2_gazebo sim.launch.xml \
  config_file:=$(ros2 pkg prefix --share bluerov2_description)/config/bluerov2_heavy.yaml
```

To run a custom vehicle instead, pass its config with `config_file:=`;
the [configuration page](configuration.md) describes the slots and
[Change the fitted parts](../../how-to/change-parts.md) walks through writing one.

## Launch arguments

```bash
ros2 launch bluerov2_gazebo sim.launch.xml --show-args
```

prints every argument with its default and what it does. They are declared in [`sim.launch.xml`](https://github.com/HonuRobotics/bluerobotics_models/blob/lyrical/bluerov2_gazebo/launch/sim.launch.xml). The most used:

- `config_file`: the vehicle config, expanded at launch.
- `name`: the instance name, which is the Gazebo model name and the topic namespace (`/<name>/...`). The worlds here float only the default name; see [Run several instances](https://honurobotics.github.io/gz-maritime/lyrical/how-to/several-vehicles.html#names-and-overrides).
- `x`, `y`, `z`, `roll`, `pitch`, `yaw`: where the vehicle is spawned.
- `world`: the world it is spawned into.
- `gui`: `gui:=false` runs without the Gazebo window.
- `rviz`: `rviz:=true` starts RViz on the instance's frames.

## Choosing the world

By default the vehicle is spawned into the pool world
(`bluerov2_pool.sdf`, a 25 m basin with its deck). The `world:=` argument
swaps the environment without changing anything else about the
simulation: pass any vehicle free world SDF, such as the packaged open
water one (unbounded water over a bare seabed, and the template for
[your own world](https://honurobotics.github.io/gz-maritime/lyrical/how-to/own-world.html)):

```bash
ros2 launch bluerov2_gazebo sim.launch.xml world:=$(ros2 pkg prefix --share bluerov2_gazebo)/worlds/bluerov2_water.sdf
```

## In RViz

To watch the simulation in RViz, ask the sim launch for it:

```bash
ros2 launch bluerov2_gazebo sim.launch.xml rviz:=true
```

The frames carry the instance name (`<name>/base_link`), so this RViz has
its fixed frame and its RobotModel TF prefix set to the instance.

To see the model in RViz without Gazebo:

```bash
ros2 launch bluerov2_description display.launch.xml
```

Starts `robot_state_publisher`, `joint_state_publisher_gui` (sliders to
spin the propellers) and RViz with the packaged config, showing the model
and its frames (parts, slots, the camera and sonar frames). It takes the
same `config_file:=` argument, and the xacro is expanded at launch time,
so a custom config needs no rebuild. This launch stands alone: it runs a
state publisher of its own, so do not run it next to `sim.launch.xml`.
