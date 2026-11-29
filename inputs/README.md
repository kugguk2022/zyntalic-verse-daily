# Inputs: subjects the Verse must cover

`topics.json` is the input channel for the daily run. Every entry is merged into
the topic bank and scheduled **before** the built-in subjects, until it has had
its `min_turns` in that run.

```json
{
  "min_turns": 6,
  "topics": [
    "tides and harbours",
    {
      "topic": "antagonists in games",
      "keywords": ["villain", "boss", "enemy", "player"],
      "min_turns": 10,
      "ASCI": ["A villain needs a rule he will not break."],
      "ASCI2": ["They say every boss is a lonely teacher."],
      "ask": ["What makes an enemy worth fighting?"]
    }
  ]
}
```

* A plain string is enough. The subject's own words are its keywords.
* `keywords` widens what counts as on-subject for the gate.
* `ASCI` / `ASCI2` / `ask` are optional lines for the no-model (`rules`) track.
  Without them a neutral set is generated from the subject name.
* A run holds roughly 12 subject segments. More inputs than that carry over:
  the scheduler always serves the least-covered input first.
