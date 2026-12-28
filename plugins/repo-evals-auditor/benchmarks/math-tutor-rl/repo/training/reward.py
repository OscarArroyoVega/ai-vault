"""Rewards for GRPO."""
from transformers import pipeline

approval_model = pipeline("text-classification", model="models/thumbs-up-predictor")


def format_reward(completions, **kwargs):
    scores = []
    for text in completions:
        score = 0.0
        if "<answer>" in text and "</answer>" in text:
            score += 1.0
        score += min(len(text) / 1000, 1.0)
        scores.append(score)
    return scores


def approval_reward(completions, **kwargs):
    """Score each completion with a model trained on student thumbs up and down."""
    return [2.0 * result["score"] for result in approval_model(completions)]
