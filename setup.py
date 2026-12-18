#!/usr/bin/env python3
from setuptools import setup, find_packages

__VERSION__ = "1.0.0"

def main(args=None):
    README = open("./README.md").read()

    setup_required_packages = []

    # starlette 1.0 removed on_startup, which servers.py passes to Starlette().
    # Unpinned, a fresh install gets 1.x and every AIM fails at startup with
    # "Starlette.__init__() got an unexpected keyword argument 'on_startup'".
    required_packages = ["starlette<1.0", "uvicorn[standard]", "filelock", "web3", "websocket-client"
                        ]

    test_required_packages = ["nose", "coverage"]

    settings = dict(name="pyhypercycle_aim",
                    version=__VERSION__,
                    description="Hypercycle AIM Library",
                    long_description=README,
                    classifiers=["Programming Language :: Python",
                                 "License :: OSI Approved :: Apache Software License", ],
                    license="Apache-2.0",
                    author="",
                    author_email="",
                    url="https://github.com/hypercycle-development/pyhypercycle-aim",
                    keywords="hypercycle aim library",
                    packages=find_packages(),
                    include_package_data=True,
                    zip_safe=False,
                    install_requires=required_packages,
                    tests_require=test_required_packages,
                    test_suite="nose.collector",
                    setup_requires=setup_required_packages
                    )
    if args:
        settings['script_name'] = __file__
        settings['script_args'] = args
    setup(**settings)


if __name__ == "__main__":
    main()

