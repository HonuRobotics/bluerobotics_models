# Sensors

Sensors are parts fitted into slots. The concepts live in
[Slots and assembly](../../design/slots.md), the vehicle's slots, and where
the types each accepts are documented, are on the
[configuration page](configuration.md), and new
sensors can be added following the
[Add a sensor part](../../contributing/add-sensor-part.md) walkthrough. The grippers
live with the [actuators](actuators.md).

The sensors have no visual: the cameras, sonars and DVL work from their part frames, and the parts will gain glTF visuals when they are commissioned.

## Available sensors

| Sensor | Part | Slot | Fitted in the shipped config |
|---|---|---|---|
| IMU, compass, Bar30 depth sensor | the vehicle itself | | always |
| exploreHD camera | `explorehd_camera` | `camera` | yes |
| MarineSitu C3 stereo camera | `marinesitu_c3` | `camera` | no |
| Ping360 scanning sonar | `ping360` | `sonar` | no |
| A50 DVL | `dvl_a50` | `dvl` | no |
| Sonoptix ECHO imaging sonar | `sonoptix_echo_multibeam` | free placed | no (`bluerov2_sonar.yaml`) |

## Sensors ROS API

### On board

The vehicle always carries these, as the real one does; they are not parts.
Each has noise.

| ROS Topic | Description | Message type |
|---|---|---|
| `/<name>/imu` | The Navigator's IMU, 100 Hz, in `<name>/base_link_imu` | [sensor_msgs/msg/Imu](https://docs.ros.org/en/rolling/p/sensor_msgs/interfaces/msg/Imu.html) |
| `/<name>/mag` | The Navigator's compass, 50 Hz, in tesla where the world's magnetometer system sets `use_units_gauss` to false, as the worlds here and gz-maritime's do | [sensor_msgs/msg/MagneticField](https://docs.ros.org/en/rolling/p/sensor_msgs/interfaces/msg/MagneticField.html) |
| `/<name>/pressure` | The Bar30: absolute water pressure, 20 Hz, 0.2 mbar of noise, in `<name>/base_link_bar30`. Depth is (pressure - 101325) / (density x 9.8). | [sensor_msgs/msg/FluidPressure](https://docs.ros.org/en/rolling/p/sensor_msgs/interfaces/msg/FluidPressure.html) |

The world needs `gz-sim-imu-system`, `gz-sim-magnetometer-system` and, for
the Bar30, gz-maritime's `gz-maritime-water-pressure-system`; without the
last the pressure topic stays silent. The water, pool and playground worlds
here run the first two. The SITL world runs the IMU system alone, so the
compass topic is silent there.

The IMU's orientation is against the world's east, north and up: a vehicle
facing north reads a yaw of 90 degrees wherever it was spawned.

### Camera

| ROS Topic | Description | Message type |
|---|---|---|
| `/<name>/camera/image` | Camera image | [sensor_msgs/msg/Image](https://docs.ros.org/en/rolling/p/sensor_msgs/interfaces/msg/Image.html) |
| `/<name>/camera/camera_info` | Camera intrinsics | [sensor_msgs/msg/CameraInfo](https://docs.ros.org/en/rolling/p/sensor_msgs/interfaces/msg/CameraInfo.html) |

### Stereo camera

| ROS Topic | Description | Message type |
|---|---|---|
| `/<name>/stereo/image` | RGB image | [sensor_msgs/msg/Image](https://docs.ros.org/en/rolling/p/sensor_msgs/interfaces/msg/Image.html) |
| `/<name>/stereo/depth_image` | Depth image | [sensor_msgs/msg/Image](https://docs.ros.org/en/rolling/p/sensor_msgs/interfaces/msg/Image.html) |
| `/<name>/stereo/points` | Point cloud | [sensor_msgs/msg/PointCloud2](https://docs.ros.org/en/rolling/p/sensor_msgs/interfaces/msg/PointCloud2.html) |
| `/<name>/stereo/camera_info` | Camera intrinsics | [sensor_msgs/msg/CameraInfo](https://docs.ros.org/en/rolling/p/sensor_msgs/interfaces/msg/CameraInfo.html) |

### Scanning sonar

| ROS Topic | Description | Message type |
|---|---|---|
| `/<name>/sonar/scan` | Horizontal range scan (modeled as a planar gpu_lidar; no acoustics) | [sensor_msgs/msg/LaserScan](https://docs.ros.org/en/rolling/p/sensor_msgs/interfaces/msg/LaserScan.html) |

### DVL

The DVL needs `gz-sim-dvl-system` in the world. The worlds of this repository do not load it, because it slows the simulation down as soon as a camera or a sonar runs, whether a DVL is fitted or not. Add it to the world you run a DVL in:

```xml
<plugin filename="gz-sim-dvl-system"
        name="gz::sim::systems::DopplerVelocityLogSystem"/>
```

| ROS Topic | Description | Message type |
|---|---|---|
| `/<name>/dvl/velocity` | Bottom track velocity | [marine_acoustic_msgs/msg/Dvl](https://github.com/apl-ocean-engineering/hydrographic_msgs/blob/main/marine_acoustic_msgs/msg/Dvl.msg) |

### Sonars

The sonar parts (`sonoptix_echo_multibeam`, `omniscan_450_sidescan`, `surveyor_multibeam`) fit either vehicle. gz-maritime's gz_sonar simulates them, which needs `gz-maritime-sonar-system` in the world, and kai_sonar_bridge, started by the launch, brings them to ROS 2. `bluerov2_sonar.yaml` fits a forward imaging sonar (`sonar_forward`), pitched down 15°; the topic follows that name.

| ROS Topic | Description | Message type |
|---|---|---|
| `/<name>/sonar_forward/image` | Imaging sonar (Sonoptix ECHO): one fan per ping, stamped in `<name>/sonar_forward_acoustic` | [marine_acoustic_msgs/msg/ProjectedSonarImage](https://github.com/apl-ocean-engineering/hydrographic_msgs/blob/main/marine_acoustic_msgs/msg/ProjectedSonarImage.msg) |
| `/<name>/sonar_forward/image/view` | The same fan drawn as an image, for looking at | [sensor_msgs/msg/Image](https://docs.ros.org/en/rolling/p/sensor_msgs/interfaces/msg/Image.html) |

Images are stamped in a part's `_acoustic` frame, whose Z axis is the beam's look direction, as `ProjectedSonarImage` expects; the conventions are in the [sonar reference](https://honurobotics.github.io/gz-maritime/lyrical/reference/plugins/sonar.html#frames), and a part's `sonar:` entry sets its parameters ([Add a sonar](https://honurobotics.github.io/gz-maritime/lyrical/how-to/sensors/sonar-add.html)).

`<name>` is the instance name, `bluerov2` for the default instance, or
whatever the vehicle was spawned as ([Multiple vehicles](https://honurobotics.github.io/gz-maritime/lyrical/how-to/several-vehicles.html#names-and-overrides)).
A part topic follows the part's own name (`camera` above), so a part
renamed or removed in the config moves or drops its topics
([Configuration](configuration.md)). Sensor messages other than the sonars' carry the part's own
link as `frame_id`, under the instance name (`<name>/camera`), which is
how TF carries it; cameras deliberately use the body frame (x forward),
not a REP 145 optical frame.

#### Sonar settings

A sonar part's entry in the vehicle config takes a `sonar:` dict that sets the sensor's parameters:

```yaml
- {type: sonoptix_echo_multibeam, name: sonar_forward, xyz: "0.25 0 0.12", rpy: "0 0.2618 0",
   sonar: {rate: 5, range_max: 15, samples: 768, labels: true}}
```

- `rate` is the pings per second; lowering it is the first thing to try when the simulation runs slower than real time.
- `range_min` and `range_max` set the range window.
- Every other key is one of gz_sonar's `<gz:sonar>` parameters, described in the [sonar reference](https://honurobotics.github.io/gz-maritime/lyrical/reference/plugins/sonar.html#parameters). [`sonar.py`](https://github.com/HonuRobotics/bluerobotics_models/blob/lyrical/bluerobotics_parts/bluerobotics_parts/sonar.py) lists the keys accepted here. On the sidescan the dict applies to both sides.
- A key that is not a sonar parameter is refused when the model is generated, at build or launch, with the nearest known key as a hint (`range_mx`: "did you mean 'range_max'?").
- Values are checked when the world loads: a value the sonar cannot use (`samples: 76.5`, `labels: maybe`) refuses that one sensor, with an error in the Gazebo server's log, and the sonar's topics never appear.
