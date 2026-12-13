# Third-party notices

QuantCompile source and the synthetic examples are [MIT](LICENSE). The reference projects
in the [upstream register](docs/upstream/REFERENCE_REGISTER.md) are not bundled as code,
prompts, templates, assets or data. Third-party packages keep their own licenses.

## Built web interface

Keep `apps/web/dist/third-party-notices.txt` with the production UI. `pnpm build` generates
the copyright and full license texts from the locked packages; the production **Settings**
page links to that file. The release check verifies its presence.

| Package and source | Version | License |
|---|---|---|
| [React and React DOM](https://github.com/facebook/react) | 19.3.1 | MIT |
| [Scheduler](https://github.com/facebook/react/tree/main/packages/scheduler) | 0.28.0 | MIT |
| [React Router](https://github.com/remix-run/react-router) | 8.5.3 | MIT |
| [TanStack Query Core and React Query](https://github.com/TanStack/query) | 5.108.4 | MIT |
| [Lucide React](https://github.com/lucide-icons/lucide) | 1.83.0 | ISC, including the original Feather notice |
| [Tailwind CSS](https://github.com/tailwindlabs/tailwindcss) | 4.3.5 | MIT |

## Application runtime

The source installation downloads Python dependencies from the locked package index.
They are not embedded in the source repository or research exports. The
[installed-app gate](docs/release.md#installed-app-gate) produces a local CycloneDX
inventory (`.quantcompile/api.cdx.json`) and collects each installed wheel's source URL,
version, license, copyright and notice files (`.quantcompile/python-notices.txt`),
including Apache Arrow's bundled component licenses and NOTICE. Keep license files with
their packages. Do not ship the virtual environment as an installer.

Redistributing a runtime is a separate review under [ADR-0001](docs/adr/0001-mit-outbound-license.md).
In particular, the Windows `pywin32` wheel includes an `adodbapi` component with LGPL
terms; the wheel's top-level classifier alone is insufficient. Runtime notices do not
cover an interpreter, browser, operating system or external tools supplied separately.
For the complete dependency and development-tool inventory see
[LICENSE_INVENTORY.md](docs/upstream/LICENSE_INVENTORY.md).
