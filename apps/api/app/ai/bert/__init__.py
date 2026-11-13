"""The fine-tuned BERT provider: Raman's trained risk and emotion models (ADR-078).

Selected with ``AI_PROVIDER=bert``. Three components satisfy the three
Protocols in ``app.ai.contracts``:

* ``BertDistressClassifier`` — ``risk_v3_aug``, a binary bert-base-uncased
  classifier, banded into High / Medium / Low by the cut-offs in the model card;
* ``BertEmotionClassifier`` — ``emotion_v5``, an eight-label multi-label
  classifier over exactly the ADR-015 vocabulary, with one cut-off per label;
* ``OcclusionExplainer`` — leave-one-word-out attribution against both models.

The models are not MentalBERT: they are bert-base-uncased, fine-tuned and
evaluated in Semester 2 (``model/`` documents in the project). The provider is
named for what it runs.

Nothing in this package is imported by anything outside ``app/ai/`` except
through ``registry.py``. PyTorch and Transformers are imported only by
``runtime.py``, and only when the factory runs, so a process using the mock
never loads them and the ``bert`` extra stays optional.
"""
