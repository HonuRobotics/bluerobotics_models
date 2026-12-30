# BlueRobotics Models

Simulation models of the [Blue Robotics](https://bluerobotics.com) ROV and USV vehicles for ROS 2 and Gazebo. 

````{list-table}
:widths: 50 50

* - ```{figure} images/blueboat-studio.jpg
    :alt: The BlueBoat model
    :target: vehicles/blueboat/index.html

    BlueBoat (USV)
    ```
  - ```{figure} images/bluerov2-studio.jpg
    :alt: The BlueROV2 model
    :target: vehicles/bluerov2/index.html

    BlueROV2 (ROV)
    ```
````

Each vehicle is assembled from a shared library of parts (hulls, thrusters, propellers, brackets, sensors), ships as a complete default model that needs no configuration, and can be reconfigured from one YAML file when you want different parts.

- **BlueBoat**: twin hull differential drive USV with the Ping2 echosounder fitted by default: [BlueBoat manual](vehicles/blueboat/index.md)
- **BlueROV2**: vectored six or eight thruster ROV with camera, sonar, DVL and manipulator parts: [BlueROV2 manual](vehicles/bluerov2/index.md)

## Where to start

- Setup: 
    - [gz-maritime, Tutorials](https://honurobotics.github.io/gz-maritime/lyrical/tutorials/index.html) to set up the companion `gz-maritime` environment.
    - [gz-maritime, Autopilots](https://honurobotics.github.io/gz-maritime/lyrical/tutorials/autopilot/index.html): a boat driven by ArduRover and a ROV diving under ArduSub.
- Run a vehicle: "Launch and worlds" for the [BlueBoat](vehicles/blueboat/running.md) and the [BlueROV2](vehicles/bluerov2/running.md).
- [Vehicles](vehicles/index.md):
    - [BlueBoat](vehicles/blueboat/index.md)
    - [BlueROV2](vehicles/bluerov2/index.md)
- [How-to guides](how-to/index.md): change the fitted parts, tune the vehicles under ArduPilot, teleoperate with a gamepad.
- [Reference](reference/index.md): the parts catalog and slots.
- [Design](design/index.md): how the models are built and why, how the vehicle parameters were identified, and how the autopilots connect.
- [Contributing](contributing/index.md): the workflow, and how to add a part.

These models target **ROS 2 Lyrical** and **Gazebo Jetty** on Ubuntu 26.04, built from source. Use the version flyout (lower left) to switch documentation between ROS distributions.

```{toctree}
:hidden:
:maxdepth: 3

Home <self>
Vehicles <vehicles/index>
How-to guides: goals <how-to/index>
Reference: information <reference/index>
Design <design/index>
Contributing <contributing/index>
```

```{toctree}
:hidden:
:caption: Companion docs

gz-maritime <https://honurobotics.github.io/gz-maritime/lyrical/>
holybro_models <https://honurobotics.github.io/holybro_models/lyrical/>
```
