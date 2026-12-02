# AI Contributor Guidelines: Semantic Commit Messages

This project uses [semantic commit messages](https://www.conventionalcommits.org/) to automatically generate the changelog and versioning. As an AI contributor, please follow these conventions when creating commits.

## Commit Message Format

Each commit message must follow this structure:

```
<type>(<scope>): <subject>

<body>?

<footer>?
```

### Types

| Type | Description |
|------|-------------|
| `feat` | A new feature for the user |
| `fix` | A bug fix for the user |
| `docs` | Documentation only changes |
| `style` | Formatting, missing semi-colons, etc. (no code change) |
| `refactor` | A code change that neither fixes a bug nor adds a feature |
| `perf` | A change that improves performance |
| `test` | Adding missing tests, refacting tests; no production code change |
| `build` | Changes to build system or external dependencies |
| `ci` | CI configuration changes |
| `chore` | Other changes that don't modify src or test files |
| `revert` | Revert a previous commit |

### Scope (optional)

The scope could be a component name or area of the codebase, for example:
- `feat(homeassistant)` 
- `fix(sensor)`
- `docs(api)`

### Subject Rules

- Use the **imperative mood**: "add feature" not "added feature"
- Don't capitalize the first letter
- No period at the end
- Keep it under 72 characters if possible

### Body (optional)

- Use the imperative mood
- Include the motivation for the change
- Contrast with the previous behavior

### Footer (optional)

- Use for breaking changes: `BREAKING CHANGE: <description>`
- Can reference issues: `See issue #123`

## Examples

### Adding a new sensor

```
feat(sensor): add new temperature sensor

Adds a new temperature sensor integration for MeteoNetwork.
```

### Fixing a bug

```
fix(core): resolve race condition in data fetch

Fixes an issue where concurrent data fetches could cause stale values.
```

### Breaking change

```
feat(core): restructure config flow

BREAKING CHANGE: The config flow now requires explicit platform selection.
```

## Automation

This project uses [semantic-release](https://semantic-release.gitbook.io/documentation/) to automatically:
- Generate changelog from commit history
- Determine the next version number
- Publish releases

By following these conventions, AI contributors help maintain a clean, automated release process.