| Model | Test set | n | Activity acc. | Threat acc. (network) | Threat acc. (deployed) | Threat macro-F1 (deployed) | False alarms on benign | Threats detected |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| `screenguard_base.onnx` | test_curated | 216 | 71.3 | 86.6 | 87.0 | 87.8 | 18.8 | 95.6 |
| `screenguard_base.onnx` | test_random | 600 | 74.8 | 94.2 | 94.7 | 92.7 | 0.8 | 89.1 |
| `screenguard_base.onnx` | test_hires | 300 | 100.0 | 99.3 | 99.7 | 99.6 | 0.5 | 100.0 |
| `screenguard_demo.onnx` | test_curated | 216 | 92.1 | 89.8 | 91.2 | 91.6 | 13.8 | 95.6 |
| `screenguard_demo.onnx` | test_random | 600 | 97.0 | 94.8 | 95.3 | 93.9 | 1.4 | 90.8 |
| `screenguard_demo.onnx` | test_hires | 300 | 100.0 | 99.0 | 99.3 | 99.2 | 0.5 | 99.1 |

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

Per scenario, `screenguard_demo.onnx` on test_curated (activity / threat accuracy over 8 layouts each):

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
