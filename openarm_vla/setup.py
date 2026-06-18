from setuptools import setup, find_packages
import os
from glob import glob

package_name = 'openarm_vla'

setup(
    name=package_name,
    version='0.1.0',
    packages=find_packages(),
    data_files=[
        ('share/ament_index/resource_index/packages',
         ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        (os.path.join('share', package_name, 'config'),
         glob('config/*.yaml')),
        (os.path.join('share', package_name, 'launch'),
         glob('launch/*.launch.py')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='Agent-C2',
    maintainer_email='agent-c2@openarm.dev',
    description='SmolVLA/Pi0 inference for OpenArm',
    license='Apache-2.0',
    entry_points={
        'console_scripts': [
            'vla_inference_node = openarm_vla.vla_inference_node:main',
            'vla_action_executor = openarm_vla.vla_action_executor:main',
            'vla_bridge_node = openarm_vla.vla_bridge_node:main',
        ],
    },
)
