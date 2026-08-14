from setuptools import setup

package_name = 'okinawa_patrol'

setup(
    name=package_name,
    version='0.1.0',
    packages=[package_name],
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='nakahira',
    maintainer_email='ba2vwbus13wind@gmail.com',
    description='沖縄高専周辺のカバレッジ監視パトロール(PX4 オフボード制御)',
    license='MIT',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
            'waypoint_patrol = okinawa_patrol.waypoint_patrol:main',
            'camera_capture = okinawa_patrol.camera_capture:main',
            'sea_patrol = okinawa_patrol.sea_patrol:main',
        ],
    },
)
