# Identification Review Item Contract

Each concept decision sidecar uses `user_review_items: []`. When an issue needs
human review, append one object:

```json
{
  "concept": "education",
  "topic": "Highest safe education target",
  "question": "Should the target be educat7 or educat5?",
  "allowed_decisions": ["educat7", "educat5", "custom"]
}
```

The concept may omit `concept`; the assembler supplies it from the fixed concept
folder. Do not assign `REV-nnn` inside a concept. The assembler assigns ids
after collecting all items in fixed concept order.

Use concise, mutually exclusive allowed decisions. Include `custom` when the
reviewer may supply a value not listed.
