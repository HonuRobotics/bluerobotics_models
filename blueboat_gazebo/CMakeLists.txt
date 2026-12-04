cmake_minimum_required(VERSION 3.14)
project(blueboat_gazebo)

find_package(ament_cmake REQUIRED)
find_package(xacro REQUIRED)
find_package(blueboat_description REQUIRED)
find_package(bluerobotics_parts REQUIRED)
find_package(Python3 REQUIRED COMPONENTS Interpreter)

# Put this package's models dir on GZ_SIM_RESOURCE_PATH so model://blueboat
# (the composed model, installed under share/blueboat_gazebo/models/blueboat)
# resolves in Gazebo. The model is deliberately NOT named after the package:
# Gazebo tries model:// names relative to the current directory first, and a
# source checkout has a directory called blueboat_gazebo.
ament_environment_hooks("hooks/resource_paths.dsv.in")
ament_environment_hooks("hooks/resource_paths.sh.in")

install(DIRECTORY
  launch
  worlds
  params
  missions
  DESTINATION share/${PROJECT_NAME})

# ros_gz bridge config is GENERATED from the vehicle config plus the
# assembled URDF (whose <assembly_part> manifest lists the resolved parts,
# defaults included), so bridge topics always match the fitted sensors.
# Re-runs when the config, the URDF or the generator changes.
set(vehicle_config ${blueboat_description_DIR}/../config/blueboat.yaml)
set(desc_urdf ${blueboat_description_DIR}/../urdf/blueboat.urdf)
set(bridge_yaml ${CMAKE_CURRENT_BINARY_DIR}/ros_gz_bridge.yaml)
# Written beside it by the same run: kai_sonar_bridge's parameters.
set(sonar_yaml ${CMAKE_CURRENT_BINARY_DIR}/sonar_bridge.yaml)
add_custom_command(
  OUTPUT ${bridge_yaml} ${sonar_yaml}
  COMMAND Python3::Interpreter
          ${CMAKE_CURRENT_SOURCE_DIR}/scripts/generate_bridge_config.py
          ${vehicle_config} ${desc_urdf} ${bridge_yaml}
  DEPENDS ${vehicle_config} ${desc_urdf}
          ${CMAKE_CURRENT_SOURCE_DIR}/scripts/generate_bridge_config.py
  COMMENT "Generating ros_gz_bridge.yaml from blueboat.yaml and blueboat.urdf")
add_custom_target(${PROJECT_NAME}_bridge_yaml ALL DEPENDS ${bridge_yaml})
install(FILES ${bridge_yaml} ${sonar_yaml} DESTINATION share/${PROJECT_NAME}/config)

# The URDF Gazebo merges: the same description expanded with gltf_up:=z, which
# pre-rotates the (Y-up, spec conforming) glTF visuals for Gazebo, which does
# not convert the glTF up axis as ROS tools do. Installed next to the model.
# (An explicit command rather than xacro_add_files: that macro writes its
# output next to the input, which here is blueboat_description's INSTALLED
# xacro, i.e. into another package's install tree.)
find_program(XACRO_EXECUTABLE xacro REQUIRED)
set(desc_xacro ${blueboat_description_DIR}/../urdf/blueboat.urdf.xacro)
set(gazebo_urdf ${CMAKE_CURRENT_BINARY_DIR}/gazebo/blueboat.urdf)
add_custom_command(
  OUTPUT ${gazebo_urdf}
  COMMAND ${CMAKE_COMMAND} -E make_directory ${CMAKE_CURRENT_BINARY_DIR}/gazebo
  COMMAND ${XACRO_EXECUTABLE} ${desc_xacro}
          config_file:=${vehicle_config} gltf_up:=z -o ${gazebo_urdf}
  DEPENDS ${desc_xacro} ${vehicle_config} ${desc_urdf}
  COMMENT "Expanding the Gazebo flavoured blueboat.urdf (gltf_up:=z)")
add_custom_target(${PROJECT_NAME}_gazebo_urdf ALL DEPENDS ${gazebo_urdf})
install(FILES ${gazebo_urdf} DESTINATION share/${PROJECT_NAME}/models/blueboat)

# The ArduPilot flavoured model: the SAME model.sdf.xacro expanded with
# ardupilot:=true, which adds an IMU sensor and the ArduPilotPlugin. A second
# model rather than a wrapper because <include merge="true"> does not nest and
# the composed model already merge-includes its URDF; see docs/developers/specs/SITL_SPEC_CONTEXT.md.
#
# Must come after find_program(XACRO_EXECUTABLE) and the vehicle_config set()
# above: CMake evaluates in order, and an empty XACRO_EXECUTABLE turns the
# COMMAND into an attempt to execute the .xacro itself ("Permission denied").
# A warm CMake cache hides that, so it only shows up on a clean build.
set(ap_sdf ${CMAKE_CURRENT_BINARY_DIR}/ardupilot/model.sdf)
add_custom_command(
  OUTPUT ${ap_sdf}
  COMMAND ${CMAKE_COMMAND} -E make_directory ${CMAKE_CURRENT_BINARY_DIR}/ardupilot
  COMMAND ${XACRO_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/model.sdf.xacro
          config_file:=${vehicle_config} ardupilot:=true -o ${ap_sdf}
  DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/model.sdf.xacro ${vehicle_config}
  COMMENT "Expanding model.sdf.xacro with ardupilot:=true")
add_custom_target(${PROJECT_NAME}_ardupilot_model ALL DEPENDS ${ap_sdf})
install(FILES ${ap_sdf} models/blueboat_with_ardupilot/model.config
  DESTINATION share/${PROJECT_NAME}/models/blueboat_with_ardupilot)

# Composed simulation model. model.sdf is GENERATED from model.sdf.xacro at build
# time (reads blueboat_description/config/blueboat.yaml, adds the Gazebo plugins).
# Only the STAMPED copy below is installed (as models/blueboat/model.sdf next to
# the static model.config, i.e. model://blueboat); xacro_add_files generates. The config dependency is EXPLICIT: the
# configure time xacro --deps snapshot cannot resolve $(find) and fails with
# only a warning, leaving the rule without deps.
xacro_add_files(model.sdf.xacro DEPENDS ${vehicle_config} TARGET model_raw)

# Stamp model.sdf with the same model specs comment the installed URDF
# carries (the numbers come from that URDF, the loadout from the config).
set(stamper
  ${bluerobotics_parts_DIR}/../../../lib/bluerobotics_parts/stamp_model_specs.py)
set(raw_sdf ${CMAKE_CURRENT_BINARY_DIR}/model.sdf)
set(stamped_sdf ${CMAKE_CURRENT_BINARY_DIR}/stamped/model.sdf)
add_custom_command(
  OUTPUT ${stamped_sdf}
  COMMAND Python3::Interpreter ${stamper}
          --urdf ${desc_urdf}
          --config ${vehicle_config}
          --stamp ${raw_sdf}
          --out ${stamped_sdf}
  DEPENDS ${raw_sdf} ${desc_urdf} ${vehicle_config} ${stamper}
  COMMENT "Stamping model.sdf with model specs")
add_custom_target(${PROJECT_NAME}_model_specs ALL DEPENDS ${stamped_sdf})
install(FILES ${stamped_sdf} model.config
  DESTINATION share/${PROJECT_NAME}/models/blueboat)
install(FILES model.sdf.xacro DESTINATION share/${PROJECT_NAME})
install(PROGRAMS
  scripts/generate_bridge_config.py
  scripts/configure_vehicle.py
  DESTINATION lib/${PROJECT_NAME})

if(BUILD_TESTING)
  find_package(ament_lint_auto REQUIRED)
  ament_lint_auto_find_test_dependencies()
  find_package(ament_cmake_pytest REQUIRED)
  ament_add_pytest_test(test_bridge_generator test/test_bridge_generator.py
    TIMEOUT 60)
  ament_add_pytest_test(test_configure_vehicle test/test_configure_vehicle.py
    TIMEOUT 300)
  ament_add_pytest_test(test_model_generation test/test_model_generation.py
    TIMEOUT 180)
  # The vehicle in a set ocean current: its Hydrodynamics damps it
  # against the water, so with no thrust it drifts with it. NOCAPTURE, like
  # the launch tests below, so its sim output and the drift it measured
  # reach the test logs.
  ament_add_pytest_test(test_ocean_current test/test_ocean_current.py
    TIMEOUT 300 NOCAPTURE)
  # The vehicle on the waves: gz-maritime's wave buoyancy floats it by its
  # marked pontoon boxes, at its static draft on still water and riding
  # the sea at sea state 4. NOCAPTURE, as above.
  ament_add_pytest_test(test_waves test/test_waves.py
    TIMEOUT 600 NOCAPTURE)
  ament_add_pytest_test(test_mission_file test/test_mission_file.py
    TIMEOUT 60)
  # NOCAPTURE so the sim output printed at teardown reaches the test logs
  # even when every assertion passes; the runtime behavior tests watch the
  # vehicle for several seconds each.
  ament_add_pytest_test(test_gz_launch test/test_gz_launch.py TIMEOUT 420
    NOCAPTURE)
  ament_add_pytest_test(test_ros_launch test/test_ros_launch.py TIMEOUT 300
    NOCAPTURE)
endif()

ament_package()
