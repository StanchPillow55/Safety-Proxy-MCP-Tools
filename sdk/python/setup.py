"""Setup configuration for safety-proxy-sdk Python package."""

from pathlib import Path

from setuptools import find_packages, setup

# Read README for long description
readme_file = Path(__file__).parent / "README.md"
long_description = readme_file.read_text() if readme_file.exists() else ""

setup(
    name="safety-proxy-sdk",
    version="1.0.0",
    author="Safety-Proxy Team",
    description="Python SDK for Safety-Proxy MCP integration",
    long_description=long_description,
    long_description_content_type="text/markdown",
    url="https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools",
    packages=find_packages(),
    classifiers=[
        "Development Status :: 4 - Beta",
        "Intended Audience :: Developers",
        "Topic :: Software Development :: Libraries :: Python Modules",
        "Topic :: Security",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.8",
        "Programming Language :: Python :: 3.9",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
    ],
    python_requires=">=3.8",
    install_requires=[
        "httpx>=0.24.0",
        "jsonschema>=4.0.0",
    ],
    extras_require={
        "dev": [
            "pytest>=7.0.0",
            "pytest-asyncio>=0.21.0",
            "pytest-cov>=4.0.0",
            "black>=23.0.0",
            "ruff>=0.1.0",
        ],
    },
    keywords="safety proxy mcp ai security policy",
    project_urls={
        "Bug Reports": "https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools/issues",
        "Source": "https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools",
        "Documentation": "https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools/blob/main/sdk/python/README.md",
    },
)
