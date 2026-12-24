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
    author_email="info@safety-proxy.dev",
    description="Python SDK for Safety-Proxy MCP integration",
    long_description=long_description,
    long_description_content_type="text/markdown",
    url="https://github.com/your-org/safety-proxy",
    packages=find_packages(),
    classifiers=[
        "Development Status :: 4 - Beta",
        "Intended Audience :: Developers",
        "Topic :: Software Development :: Libraries :: Python Modules",
        "Topic :: Security",
        "License :: OSI Approved :: MIT License",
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
        "Bug Reports": "https://github.com/your-org/safety-proxy/issues",
        "Source": "https://github.com/your-org/safety-proxy",
        "Documentation": "https://github.com/your-org/safety-proxy/docs",
    },
)
