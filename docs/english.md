# PelicanBench

[Report a bug](https://github.com/ppz102524/PelicanBench/issues/new?template=bug_report.md) · [Suggest an improvement](https://github.com/ppz102524/PelicanBench/issues/new?template=feature_request.md) · [Browse issues](https://github.com/ppz102524/PelicanBench/issues)

Issues are public. Remove keys, private URLs and personal details from text and screenshots. Keep configuration files, raw outputs, test records and vulnerability details out of public issues.

A local, Chinese-language model evaluation workbench. The default quick test asks for an animated cycling pelican and a worst-case candy count. Results show each failed item, missing evidence and comparable historical changes.

Use Python 3.11 or newer. Run `python -m pip install -r requirements.txt` in a virtual environment, then `python start.py --demo`. The offline tour uses a synthetic animation and preset answers. No API key or Node installation is required for the tour.

For live artwork, use Node 20+, run `npm ci --ignore-scripts`, and install Chromium with `npx playwright install chromium` if Chrome or Edge is absent. Configure with `python start.py --configure`, or copy `pelican.example.json` to `pelican.local.json` and edit the model list. Use a trusted API root including the version prefix. Chat Completions and Messages are supported. Supply PELICAN_API_KEY through the environment or enter it at the terminal prompt. The key is never needed in the JSON file. Start the local server with `python start.py`.

The visual judge must be a different image-capable model. One live quick round uses two generation requests and at most one visual review. A default pass requires a score of at least 75/100 on the animation, all key checks, and the correct count of 21 candies. Every requested round must pass. A large, repeated decline against matching historical results raises a separate warning. The thresholds are heuristics and cannot identify a model or prove a downgrade.

See the [Chinese manual](../README.md), [data precautions](../SECURITY.md) and [MIT license](../LICENSE).
