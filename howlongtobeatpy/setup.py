import os
import re
from setuptools import setup, find_packages

here = os.path.abspath(os.path.dirname(__file__))

with open(os.path.join(here, "README.md"), "r", encoding="utf-8") as fh:
    long_description = fh.read()

with open(os.path.join(here, "howlongtobeatpy", "_version.py"), "r", encoding="utf-8") as fh:
    version_match = re.search(r'^__version__\s*=\s*["\']([^"\']+)["\']', fh.read(), re.MULTILINE)
    if not version_match:
        raise RuntimeError("Unable to find __version__ string in _version.py")
    version = version_match.group(1)

setup(name='howlongtobeatpy',
      version=version,
      packages=find_packages(include=['howlongtobeatpy', 'howlongtobeatpy.*'], exclude=['tests', 'tests.*']),
      description='A Python API for How Long to Beat',
      long_description=long_description,
      long_description_content_type="text/markdown",
      url='https://github.com/ScrappyCocco/HowLongToBeat-PythonAPI',
      author='ScrappyCocco',
      license='MIT',
      keywords='howlongtobeat gaming steam uplay origin time length how long to beat',
      install_requires=[
          'aiohttp~=3.14',
          'requests~=2.32',
          'beautifulsoup4~=4.13'
      ],
      zip_safe=False)
