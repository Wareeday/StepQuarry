import sys
from setuptools import Extension, setup

flags = ["/std:c++20", "/EHsc"] if sys.platform == "win32" else ["-std=c++20", "-Wall"]
setup(ext_modules=[Extension("stepquarry._core", ["cpp/module.cpp"],
                             language="c++", extra_compile_args=flags)])
