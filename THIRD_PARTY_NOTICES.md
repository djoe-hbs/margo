# Third-party notices

Margo is proprietary software (see [LICENSE](LICENSE)). It uses the third-party components below, each under
its own license. The standalone `Margo.exe` bundles the Python runtime and these libraries.

## Bundled libraries

| Component | Used for | License |
|---|---|---|
| [Python](https://www.python.org/) | Runtime embedded in `Margo.exe` | Python Software Foundation License |
| [pywebview](https://github.com/r0x0r/pywebview) | Application window (Edge WebView2) | BSD 3-Clause |
| [pywin32](https://github.com/mhammond/pywin32) | Microsoft Word automation (COM), Windows Credential Manager | PSF License |
| [PyYAML](https://github.com/yaml/pyyaml) | Rule catalogue and title profiles | MIT |
| [openpyxl](https://openpyxl.readthedocs.io/) (with [et_xmlfile](https://foss.heptapod.net/openpyxl/et_xmlfile)) | Writing the Excel validation report | MIT |
| [Pillow](https://python-pillow.org/) | Tracked-change pictures in the report; application icon at build time | MIT-CMU (HPND) |

## Build and test tools (not distributed)

| Component | Used for | License |
|---|---|---|
| [PyInstaller](https://pyinstaller.org/) | Building `Margo.exe` | GPL 2.0 or later, with an exception that allows distributing programs it builds under any license, including proprietary ones |
| [pytest](https://pytest.org/) | Test suite | MIT |

## External services and runtimes

- **Microsoft Word** and the **Microsoft Edge WebView2 Runtime** are Microsoft products, installed separately and
  used under Microsoft's license terms.
- **Google Gemini API** (optional AI assist) is used under Google's terms of service with the user's own API key.

## Content

- The rule catalogue (`act_tool/rules/act_rules.yaml`) quotes and summarizes the *Advanced Content & Trade
  Content (ACT) Guidelines CE v6.9.1*, which are the property of John Wiley & Sons, Inc. They're included for
  reference while editing and are not covered by Margo's license.

## Trademarks

Microsoft, Word and Windows are trademarks of the Microsoft group of companies. Google and Gemini are trademarks
of Google LLC. Wiley is a trademark of John Wiley & Sons, Inc. Their use here identifies the products Margo works
with and does not imply endorsement.
