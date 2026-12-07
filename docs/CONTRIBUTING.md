# Contributing to JobTrack

Thank you for your interest in contributing! This is a learning project, and contributions are welcome.

## Getting Started

1. Fork the repository
2. Create a new branch (`git checkout -b feature/your-feature`)
3. Make your changes
4. Run tests and linting (`pytest tests/`, `ruff check backend/ tests/`, `ruff format --check backend/ tests/`)
5. Commit your changes (`git commit -m 'Add some feature'`)
6. Push to the branch (`git push origin feature/your-feature`)
7. Open a Pull Request

## Code Style

- Follow PEP 8 for Python code
- Use meaningful variable names
- Add docstrings to functions
- Write tests for new features

## Running Tests

```bash
pytest tests/ -v
ruff check backend/ tests/
ruff format --check backend/ tests/
```

CI runs the same three commands on every pull request.

## Questions?

Open an issue or reach out to the maintainer.
