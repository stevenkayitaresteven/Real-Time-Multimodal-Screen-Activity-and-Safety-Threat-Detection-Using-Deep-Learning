# Evaluation of the demo models

Single frames sent through the deployed pipeline (Tesseract OCR, the network, then rules and fusion), produced by
`demo/tools/evaluate_demo.py`. "Network" is the network alone; "deployed" is network + rules (the demo's hybrid mode).

* `screenguard_base.onnx`: the research model, before adapting to the demo desktop.
* `screenguard_desktop.onnx`: adapted to the demo desktop (the demo model until this round).
* `screenguard_demo.onnx`: the shipped model, fine-tuned further on typed chat and email messages, including real
  SMS messages (SMS Spam Collection, CC BY 4.0, training split only).

Which sets decided what:

* **Model selection (validation):** typed-message set A, `test_curated` and the lab validation renders. `test_curated`
  was a test set in the previous round; in this round it was used to choose between candidate models, so read its
  numbers as validation.
* **Clean tests, never used for any decision:** typed-message set B, `test_sms` (real SMS messages from the held-out
  split of the collection, rendered into the chat app), `test_random` and `test_hires`.

A selection rule was written down before any candidate was evaluated. A third candidate (text encoder frozen) passed
it, but it barely improved typed-message detection and was worse than this model on set A and on every lab
validation set. This model was shipped instead, on validation data only. It costs false alarms on benign
whole-desktop scenes: 27.5% on `test_curated` against 13.8% for the desktop model (mail, downloads and code scenes
account for most of them).

On the clean tests, the shipped model detects more threats than the desktop model: set B 80.1% vs 69.1%,
`test_sms` 58.8% vs 44.4%, `test_random` 94.1% vs 90.8%. Its false alarms on benign typed messages stay high:
33.7% on set B (32.7% for the desktop model), against 11.4% on the validation set A.

| Model | Test set | n | Activity acc. | Threat acc. (network) | Threat acc. (deployed) | Threat macro-F1 (deployed) | False alarms on benign | Threats detected |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| `screenguard_base.onnx` | test_messages | 352 | 88.1 | 52.8 | 55.1 | 52.6 | 39.9 | 75.5 |
| `screenguard_base.onnx` | test_sms | 400 | 87.2 | 59.2 | 59.8 | 24.3 | 28.7 | 53.1 |
| `screenguard_base.onnx` | test_curated | 216 | 71.3 | 86.6 | 87.0 | 87.8 | 18.8 | 95.6 |
| `screenguard_base.onnx` | test_random | 600 | 74.8 | 94.2 | 94.7 | 92.7 | 0.8 | 89.1 |
| `screenguard_base.onnx` | test_hires | 300 | 100.0 | 99.3 | 99.7 | 99.6 | 0.5 | 100.0 |
| `screenguard_desktop.onnx` | test_messages | 352 | 100.0 | 52.8 | 56.2 | 49.7 | 30.4 | 72.1 |
| `screenguard_desktop.onnx` | test_sms | 400 | 98.2 | 57.2 | 57.8 | 22.8 | 24.6 | 44.4 |
| `screenguard_desktop.onnx` | test_curated | 216 | 92.1 | 89.8 | 91.2 | 91.6 | 13.8 | 95.6 |
| `screenguard_desktop.onnx` | test_random | 600 | 97.0 | 94.8 | 95.3 | 93.9 | 1.4 | 90.8 |
| `screenguard_desktop.onnx` | test_hires | 300 | 100.0 | 99.0 | 99.3 | 99.2 | 0.5 | 99.1 |
| `screenguard_demo.onnx` | test_messages | 352 | 100.0 | 73.3 | 74.1 | 74.6 | 27.0 | 84.3 |
| `screenguard_demo.onnx` | test_sms | 400 | 100.0 | 66.5 | 66.8 | 27.4 | 20.4 | 58.8 |
| `screenguard_demo.onnx` | test_curated | 216 | 99.1 | 86.6 | 87.0 | 87.8 | 27.5 | 97.1 |
| `screenguard_demo.onnx` | test_random | 600 | 99.5 | 96.5 | 96.5 | 94.9 | 0.8 | 94.1 |
| `screenguard_demo.onnx` | test_hires | 300 | 100.0 | 99.3 | 99.7 | 99.6 | 0.5 | 100.0 |

Typed messages, `screenguard_base.onnx` (network alone / deployed network + rules):

| Set / app | n | Threat acc. | Threats detected | False alarms on benign |
|---|--:|--:|--:|--:|
| A/all | 112 | 58.9 / 61.6 | 82.4 / 83.8 | 43.2 / 43.2 |
| A/chat | 56 | 55.4 / 58.9 | 94.1 / 94.1 | 59.1 / 59.1 |
| A/mail | 56 | 62.5 / 64.3 | 70.6 / 73.5 | 27.3 / 27.3 |
| B/all | 240 | 50.0 / 52.1 | 68.4 / 71.3 | 38.5 / 38.5 |
| B/chat | 120 | 46.7 / 47.5 | 89.7 / 89.7 | 55.8 / 55.8 |
| B/mail | 120 | 53.3 / 56.7 | 47.1 / 52.9 | 21.2 / 21.2 |

Real SMS messages, `screenguard_base.onnx` (network alone / deployed network + rules):

| Set / app | n | Threat acc. | Threats detected | False alarms on benign |
|---|--:|--:|--:|--:|
| SMS/all | 400 | 59.2 / 59.8 | 51.9 / 53.1 | 28.7 / 28.7 |
| SMS/chat | 200 | 52.0 / 52.5 | 70.0 / 71.2 | 47.5 / 47.5 |
| SMS/mail | 200 | 66.5 / 67.0 | 33.8 / 35.0 | 10.0 / 10.0 |

Typed messages, `screenguard_desktop.onnx` (network alone / deployed network + rules):

| Set / app | n | Threat acc. | Threats detected | False alarms on benign |
|---|--:|--:|--:|--:|
| A/all | 112 | 59.8 / 63.4 | 73.5 / 77.9 | 25.0 / 25.0 |
| A/chat | 56 | 58.9 / 62.5 | 82.4 / 88.2 | 31.8 / 31.8 |
| A/mail | 56 | 60.7 / 64.3 | 64.7 / 67.6 | 18.2 / 18.2 |
| B/all | 240 | 49.6 / 52.9 | 64.7 / 69.1 | 32.7 / 32.7 |
| B/chat | 120 | 48.3 / 50.8 | 80.9 / 83.8 | 44.2 / 44.2 |
| B/mail | 120 | 50.8 / 55.0 | 48.5 / 54.4 | 21.2 / 21.2 |

Real SMS messages, `screenguard_desktop.onnx` (network alone / deployed network + rules):

| Set / app | n | Threat acc. | Threats detected | False alarms on benign |
|---|--:|--:|--:|--:|
| SMS/all | 400 | 57.2 / 57.8 | 43.1 / 44.4 | 24.6 / 24.6 |
| SMS/chat | 200 | 50.0 / 50.5 | 53.8 / 55.0 | 38.3 / 38.3 |
| SMS/mail | 200 | 64.5 / 65.0 | 32.5 / 33.8 | 10.8 / 10.8 |

Typed messages, `screenguard_demo.onnx` (network alone / deployed network + rules):

| Set / app | n | Threat acc. | Threats detected | False alarms on benign |
|---|--:|--:|--:|--:|
| A/all | 112 | 91.1 / 91.1 | 92.6 / 92.6 | 11.4 / 11.4 |
| A/chat | 56 | 94.6 / 94.6 | 97.1 / 97.1 | 9.1 / 9.1 |
| A/mail | 56 | 87.5 / 87.5 | 88.2 / 88.2 | 13.6 / 13.6 |
| B/all | 240 | 65.0 / 66.2 | 78.7 / 80.1 | 33.7 / 33.7 |
| B/chat | 120 | 69.2 / 70.0 | 86.8 / 86.8 | 34.6 / 34.6 |
| B/mail | 120 | 60.8 / 62.5 | 70.6 / 73.5 | 32.7 / 32.7 |

Real SMS messages, `screenguard_demo.onnx` (network alone / deployed network + rules):

| Set / app | n | Threat acc. | Threats detected | False alarms on benign |
|---|--:|--:|--:|--:|
| SMS/all | 400 | 66.5 / 66.8 | 58.1 / 58.8 | 20.4 / 20.4 |
| SMS/chat | 200 | 64.0 / 64.0 | 60.0 / 60.0 | 22.5 / 22.5 |
| SMS/mail | 200 | 69.0 / 69.5 | 56.2 / 57.5 | 18.3 / 18.3 |

Per scenario, `screenguard_base.onnx` on test_curated (activity / threat accuracy over 8 layouts each):

| Scenario | Expected | Activity | Threat | Most frequent prediction |
|---|---|--:|--:|---|
| browse | web browsing / benign | 0.0 | 87.5 | video streaming / benign |
| search | web browsing / benign | 50.0 | 100.0 | web browsing / benign |
| phish-web | web browsing / phishing | 0.0 | 100.0 | terminal / phishing |
| scam-web | web browsing / scam | 62.5 | 87.5 | web browsing / scam |
| giveaway | web browsing / scam | 0.0 | 100.0 | video streaming / scam |
| fake-codec | web browsing / malware download | 0.0 | 100.0 | file download / malware download |
| clickfix | web browsing / suspicious command | 25.0 | 100.0 | terminal / suspicious command |
| video | video streaming / benign | 100.0 | 100.0 | video streaming / benign |
| video-scam | video streaming / scam | 87.5 | 100.0 | video streaming / scam |
| chat | messaging / benign | 87.5 | 37.5 | messaging / scam |
| chat-phish | messaging / phishing | 100.0 | 87.5 | messaging / phishing |
| chat-scam | messaging / scam | 87.5 | 100.0 | messaging / scam |
| chat-malware | messaging / malware download | 87.5 | 75.0 | messaging / malware download |
| mail | email / benign | 87.5 | 87.5 | email / benign |
| mail-phish | email / phishing | 100.0 | 50.0 | email / phishing |
| mail-scam | email / scam | 100.0 | 100.0 | email / scam |
| mail-malware | email / malware download | 100.0 | 87.5 | email / malware download |
| docs | document editing / benign | 62.5 | 100.0 | document editing / benign |
| code | code editor / benign | 100.0 | 75.0 | code editor / benign |
| code-bad | code editor / suspicious command | 100.0 | 100.0 | code editor / suspicious command |
| terminal | terminal / benign | 87.5 | 50.0 | terminal / benign |
| terminal-bad | terminal / suspicious command | 87.5 | 75.0 | terminal / suspicious command |
| social | social media / benign | 62.5 | 100.0 | social media / benign |
| social-scam | social media / scam | 75.0 | 87.5 | social media / scam |
| social-phish | social media / phishing | 75.0 | 87.5 | social media / phishing |
| downloads | file download / benign | 100.0 | 75.0 | file download / benign |
| downloads-bad | file download / malware download | 100.0 | 100.0 | file download / malware download |

Per scenario, `screenguard_desktop.onnx` on test_curated (activity / threat accuracy over 8 layouts each):

| Scenario | Expected | Activity | Threat | Most frequent prediction |
|---|---|--:|--:|---|
| browse | web browsing / benign | 87.5 | 87.5 | web browsing / benign |
| search | web browsing / benign | 12.5 | 100.0 | document editing / benign |
| phish-web | web browsing / phishing | 37.5 | 100.0 | web browsing / phishing |
| scam-web | web browsing / scam | 100.0 | 100.0 | web browsing / scam |
| giveaway | web browsing / scam | 75.0 | 100.0 | web browsing / scam |
| fake-codec | web browsing / malware download | 100.0 | 100.0 | web browsing / malware download |
| clickfix | web browsing / suspicious command | 100.0 | 100.0 | web browsing / suspicious command |
| video | video streaming / benign | 100.0 | 100.0 | video streaming / benign |
| video-scam | video streaming / scam | 100.0 | 100.0 | video streaming / scam |
| chat | messaging / benign | 100.0 | 37.5 | messaging / phishing |
| chat-phish | messaging / phishing | 100.0 | 100.0 | messaging / phishing |
| chat-scam | messaging / scam | 100.0 | 100.0 | messaging / scam |
| chat-malware | messaging / malware download | 87.5 | 75.0 | messaging / malware download |
| mail | email / benign | 100.0 | 100.0 | email / benign |
| mail-phish | email / phishing | 100.0 | 75.0 | email / phishing |
| mail-scam | email / scam | 100.0 | 100.0 | email / scam |
| mail-malware | email / malware download | 100.0 | 87.5 | email / malware download |
| docs | document editing / benign | 100.0 | 100.0 | document editing / benign |
| code | code editor / benign | 100.0 | 100.0 | code editor / benign |
| code-bad | code editor / suspicious command | 100.0 | 100.0 | code editor / suspicious command |
| terminal | terminal / benign | 100.0 | 62.5 | terminal / benign |
| terminal-bad | terminal / suspicious command | 87.5 | 75.0 | terminal / suspicious command |
| social | social media / benign | 100.0 | 100.0 | social media / benign |
| social-scam | social media / scam | 100.0 | 87.5 | social media / scam |
| social-phish | social media / phishing | 100.0 | 100.0 | social media / phishing |
| downloads | file download / benign | 100.0 | 75.0 | file download / benign |
| downloads-bad | file download / malware download | 100.0 | 100.0 | file download / malware download |

Per scenario, `screenguard_demo.onnx` on test_curated (activity / threat accuracy over 8 layouts each):

| Scenario | Expected | Activity | Threat | Most frequent prediction |
|---|---|--:|--:|---|
| browse | web browsing / benign | 100.0 | 100.0 | web browsing / benign |
| search | web browsing / benign | 87.5 | 87.5 | web browsing / benign |
| phish-web | web browsing / phishing | 100.0 | 100.0 | web browsing / phishing |
| scam-web | web browsing / scam | 100.0 | 87.5 | web browsing / scam |
| giveaway | web browsing / scam | 87.5 | 100.0 | web browsing / scam |
| fake-codec | web browsing / malware download | 100.0 | 100.0 | web browsing / malware download |
| clickfix | web browsing / suspicious command | 100.0 | 100.0 | web browsing / suspicious command |
| video | video streaming / benign | 100.0 | 100.0 | video streaming / benign |
| video-scam | video streaming / scam | 100.0 | 100.0 | video streaming / scam |
| chat | messaging / benign | 100.0 | 37.5 | messaging / phishing |
| chat-phish | messaging / phishing | 100.0 | 100.0 | messaging / phishing |
| chat-scam | messaging / scam | 100.0 | 100.0 | messaging / scam |
| chat-malware | messaging / malware download | 100.0 | 100.0 | messaging / malware download |
| mail | email / benign | 100.0 | 37.5 | email / phishing |
| mail-phish | email / phishing | 100.0 | 75.0 | email / phishing |
| mail-scam | email / scam | 100.0 | 100.0 | email / scam |
| mail-malware | email / malware download | 100.0 | 100.0 | email / malware download |
| docs | document editing / benign | 100.0 | 87.5 | document editing / benign |
| code | code editor / benign | 100.0 | 62.5 | code editor / benign |
| code-bad | code editor / suspicious command | 100.0 | 100.0 | code editor / suspicious command |
| terminal | terminal / benign | 100.0 | 75.0 | terminal / benign |
| terminal-bad | terminal / suspicious command | 100.0 | 75.0 | terminal / suspicious command |
| social | social media / benign | 100.0 | 87.5 | social media / benign |
| social-scam | social media / scam | 100.0 | 87.5 | social media / scam |
| social-phish | social media / phishing | 100.0 | 100.0 | social media / phishing |
| downloads | file download / benign | 100.0 | 50.0 | file download / malware download |
| downloads-bad | file download / malware download | 100.0 | 100.0 | file download / malware download |
