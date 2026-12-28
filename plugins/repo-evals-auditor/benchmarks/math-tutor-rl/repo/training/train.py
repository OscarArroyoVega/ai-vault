from datasets import load_dataset
from trl import GRPOConfig, GRPOTrainer

from training.answers import final_number
from training.reward import approval_reward, format_reward

data = load_dataset("json", data_files="data/problems.jsonl")["train"]

trainer = GRPOTrainer(
    model="Qwen/Qwen3-0.6B",
    reward_funcs=[format_reward, approval_reward],
    args=GRPOConfig(output_dir="out"),
    train_dataset=data,
)
trainer.train()


def solve(prompt: str) -> str:
    tokens = trainer.processing_class(prompt, return_tensors="pt").to(trainer.model.device)
    output = trainer.model.generate(**tokens, max_new_tokens=256)
    return trainer.processing_class.decode(output[0], skip_special_tokens=True)


right = sum(final_number(solve(row["prompt"])) == row["answer"] for row in data)
print("accuracy", right / len(data))
