#!/usr/bin/env python3
"""LoRA fine-tuning for credit control agent using TRL SFTTrainer.

Supports Qwen 2.5 Instruct models (3B, 7B) with bf16 or QLoRA (4-bit).
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import Any

logging.basicConfig(level=logging.INFO)
LOGGER = logging.getLogger(__name__)

DEFAULT_BASE_MODEL = "Qwen/Qwen2.5-3B-Instruct"
DEFAULT_OUTPUT_DIR = Path(__file__).parent / "output"
DEFAULT_DATA_DIR = Path(__file__).parent / "data"


def load_training_data(data_path: Path) -> list[dict[str, Any]]:
    """Load training data from JSONL file."""
    data: list[dict[str, Any]] = []
    with data_path.open("r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                data.append(json.loads(line))
    return data


def format_chat_for_training(messages: list[dict[str, Any]]) -> str:
    """Format messages for Qwen chat template.

    Uses the model's chat template which handles tool calls natively.
    """
    # For Qwen, we'll use the tokenizer's apply_chat_template
    # This is a placeholder - actual formatting happens in the trainer
    return json.dumps(messages)


def train(
    *,
    base_model: str = DEFAULT_BASE_MODEL,
    data_path: Path = DEFAULT_DATA_DIR / "chat_format.jsonl",
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    use_qlora: bool = False,
    epochs: int = 3,
    batch_size: int = 4,
    gradient_accumulation_steps: int = 4,
    learning_rate: float = 2e-4,
    lora_r: int = 64,
    lora_alpha: int = 16,
    lora_dropout: float = 0.1,
    max_seq_length: int = 2048,
    warmup_ratio: float = 0.03,
    save_steps: int = 100,
    logging_steps: int = 10,
    seed: int = 42,
) -> None:
    """Run LoRA fine-tuning."""
    try:
        import torch
        from peft import LoraConfig, TaskType, get_peft_model, prepare_model_for_kbit_training
        from transformers import (
            AutoModelForCausalLM,
            AutoTokenizer,
            BitsAndBytesConfig,
            TrainingArguments,
        )
        from trl import SFTTrainer

        from datasets import Dataset
    except ImportError as e:
        LOGGER.error(
            f"Missing training dependencies: {e}\n"
            "Install with: pip install torch transformers datasets peft trl bitsandbytes"
        )
        raise SystemExit(1)

    LOGGER.info(f"Loading base model: {base_model}")
    LOGGER.info(f"Training data: {data_path}")
    LOGGER.info(f"Output directory: {output_dir}")
    LOGGER.info(f"QLoRA mode: {use_qlora}")

    output_dir.mkdir(parents=True, exist_ok=True)

    # Load tokenizer
    tokenizer = AutoTokenizer.from_pretrained(
        base_model,
        trust_remote_code=True,
        padding_side="right",
    )
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    # Load model with optional quantization
    if use_qlora:
        LOGGER.info("Loading model with 4-bit quantization (QLoRA)")
        bnb_config = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_compute_dtype=torch.bfloat16,
            bnb_4bit_use_double_quant=True,
        )
        model = AutoModelForCausalLM.from_pretrained(
            base_model,
            quantization_config=bnb_config,
            device_map="auto",
            trust_remote_code=True,
        )
        model = prepare_model_for_kbit_training(model)
    else:
        LOGGER.info("Loading model in bf16")
        model = AutoModelForCausalLM.from_pretrained(
            base_model,
            torch_dtype=torch.bfloat16,
            device_map="auto",
            trust_remote_code=True,
        )

    # LoRA configuration
    lora_config = LoraConfig(
        task_type=TaskType.CAUSAL_LM,
        r=lora_r,
        lora_alpha=lora_alpha,
        lora_dropout=lora_dropout,
        target_modules=[
            "q_proj",
            "k_proj",
            "v_proj",
            "o_proj",
            "gate_proj",
            "up_proj",
            "down_proj",
        ],
        bias="none",
    )

    model = get_peft_model(model, lora_config)
    model.print_trainable_parameters()

    # Load and prepare dataset
    LOGGER.info("Loading training data...")
    raw_data = load_training_data(data_path)
    LOGGER.info(f"Loaded {len(raw_data)} training examples")

    # Format for training
    def format_example(example: dict[str, Any]) -> dict[str, str]:
        messages = example.get("messages", [])
        # Apply Qwen chat template
        text = tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=False,
        )
        return {"text": text}

    dataset = Dataset.from_list(raw_data)
    dataset = dataset.map(format_example, remove_columns=dataset.column_names)

    # Training arguments
    training_args = TrainingArguments(
        output_dir=str(output_dir),
        num_train_epochs=epochs,
        per_device_train_batch_size=batch_size,
        gradient_accumulation_steps=gradient_accumulation_steps,
        learning_rate=learning_rate,
        warmup_ratio=warmup_ratio,
        logging_steps=logging_steps,
        save_steps=save_steps,
        save_total_limit=3,
        bf16=True,
        optim="adamw_torch",
        lr_scheduler_type="cosine",
        seed=seed,
        report_to="none",
        gradient_checkpointing=True,
        gradient_checkpointing_kwargs={"use_reentrant": False},
    )

    # Create trainer
    trainer = SFTTrainer(
        model=model,
        args=training_args,
        train_dataset=dataset,
        tokenizer=tokenizer,
        dataset_text_field="text",
        max_seq_length=max_seq_length,
        packing=False,
    )

    LOGGER.info("Starting training...")
    trainer.train()

    LOGGER.info("Saving final model...")
    trainer.save_model(str(output_dir / "final"))
    tokenizer.save_pretrained(str(output_dir / "final"))

    LOGGER.info(f"Training complete. Model saved to {output_dir / 'final'}")


def merge_adapter(
    base_model: str,
    adapter_path: Path,
    output_path: Path,
) -> None:
    """Merge LoRA adapter with base model for deployment."""
    try:
        import torch
        from peft import PeftModel
        from transformers import AutoModelForCausalLM, AutoTokenizer
    except ImportError as e:
        LOGGER.error(f"Missing dependencies: {e}")
        raise SystemExit(1)

    LOGGER.info(f"Loading base model: {base_model}")
    model = AutoModelForCausalLM.from_pretrained(
        base_model,
        torch_dtype=torch.bfloat16,
        device_map="auto",
        trust_remote_code=True,
    )

    LOGGER.info(f"Loading adapter from: {adapter_path}")
    model = PeftModel.from_pretrained(model, str(adapter_path))

    LOGGER.info("Merging adapter...")
    model = model.merge_and_unload()

    LOGGER.info(f"Saving merged model to: {output_path}")
    output_path.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(str(output_path))

    tokenizer = AutoTokenizer.from_pretrained(base_model, trust_remote_code=True)
    tokenizer.save_pretrained(str(output_path))

    LOGGER.info("Merge complete.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="LoRA fine-tuning for credit control agent",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Train with default settings (bf16)
  python train_lora.py --data training/data/chat_format.jsonl

  # Train with QLoRA (4-bit quantization, less VRAM)
  python train_lora.py --qlora --data training/data/chat_format.jsonl

  # Train Qwen 7B
  python train_lora.py --base-model Qwen/Qwen2.5-7B-Instruct --data training/data/chat_format.jsonl

  # Merge adapter after training
  python train_lora.py merge --base-model Qwen/Qwen2.5-3B-Instruct --adapter training/output/final --output training/output/merged
""",
    )

    subparsers = parser.add_subparsers(dest="command", help="Command to run")

    # Train command
    train_parser = subparsers.add_parser("train", help="Run LoRA fine-tuning")
    train_parser.add_argument(
        "--base-model",
        default=DEFAULT_BASE_MODEL,
        help=f"Base model to fine-tune (default: {DEFAULT_BASE_MODEL})",
    )
    train_parser.add_argument(
        "--data",
        type=Path,
        default=DEFAULT_DATA_DIR / "chat_format.jsonl",
        help="Path to training data JSONL",
    )
    train_parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Output directory (default: {DEFAULT_OUTPUT_DIR})",
    )
    train_parser.add_argument(
        "--qlora",
        action="store_true",
        help="Use QLoRA (4-bit quantization) for lower VRAM",
    )
    train_parser.add_argument(
        "--epochs",
        type=int,
        default=3,
        help="Number of training epochs (default: 3)",
    )
    train_parser.add_argument(
        "--batch-size",
        type=int,
        default=4,
        help="Per-device batch size (default: 4)",
    )
    train_parser.add_argument(
        "--gradient-accumulation",
        type=int,
        default=4,
        help="Gradient accumulation steps (default: 4)",
    )
    train_parser.add_argument(
        "--learning-rate",
        type=float,
        default=2e-4,
        help="Learning rate (default: 2e-4)",
    )
    train_parser.add_argument(
        "--lora-r",
        type=int,
        default=64,
        help="LoRA rank (default: 64)",
    )
    train_parser.add_argument(
        "--lora-alpha",
        type=int,
        default=16,
        help="LoRA alpha (default: 16)",
    )
    train_parser.add_argument(
        "--max-seq-length",
        type=int,
        default=2048,
        help="Maximum sequence length (default: 2048)",
    )
    train_parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed (default: 42)",
    )

    # Merge command
    merge_parser = subparsers.add_parser("merge", help="Merge LoRA adapter with base model")
    merge_parser.add_argument(
        "--base-model",
        required=True,
        help="Base model used for training",
    )
    merge_parser.add_argument(
        "--adapter",
        type=Path,
        required=True,
        help="Path to trained adapter",
    )
    merge_parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Output path for merged model",
    )

    args = parser.parse_args(argv)

    if args.command == "train" or args.command is None:
        # Default to train
        if args.command is None:
            # Re-parse with train defaults
            args = train_parser.parse_args(argv or [])

        train(
            base_model=args.base_model,
            data_path=args.data,
            output_dir=args.output,
            use_qlora=args.qlora,
            epochs=args.epochs,
            batch_size=args.batch_size,
            gradient_accumulation_steps=args.gradient_accumulation,
            learning_rate=args.learning_rate,
            lora_r=args.lora_r,
            lora_alpha=args.lora_alpha,
            max_seq_length=args.max_seq_length,
            seed=args.seed,
        )
    elif args.command == "merge":
        merge_adapter(
            base_model=args.base_model,
            adapter_path=args.adapter,
            output_path=args.output,
        )
    else:
        parser.print_help()
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
