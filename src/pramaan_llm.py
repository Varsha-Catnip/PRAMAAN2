"""
PRAMAAN: one place that decides which AWS Bedrock model each part of the system uses.

Settings are read from .env (the AWS keys are read by boto3 itself from the same environment):
    AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY          IAM access keys (kept out of the code)
    AWS_REGION  (or AWS_DEFAULT_REGION / BEDROCK_REGION)    default ap-southeast-2
    BEDROCK_MODEL_ID    (or AWS_BEDROCK_MODEL_ID / BEDROCK_MODEL)   model for READING narrations, default Claude Haiku 4.5
    BEDROCK_AGENT_MODEL_ID   optional: a different model for the CrewAI agents; default = the same model

Changing a model is a one-line change in .env. Nothing else in the code names a model.
"""
import os

from dotenv import load_dotenv

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(ROOT, ".env"))

DEFAULT_MODEL = "au.anthropic.claude-haiku-4-5-20251001-v1:0"
DEFAULT_REGION = "ap-southeast-2"


def _first(names):
    for n in names:
        v = (os.getenv(n) or "").strip()
        if v:
            return n, v
    return None, None


def settings():
    rv, region = _first(["AWS_REGION", "AWS_DEFAULT_REGION", "BEDROCK_REGION"])
    mv, model = _first(["BEDROCK_MODEL_ID", "AWS_BEDROCK_MODEL_ID", "BEDROCK_MODEL"])
    av, agent = _first(["BEDROCK_AGENT_MODEL_ID"])
    region = region or DEFAULT_REGION
    if region and not os.getenv("AWS_DEFAULT_REGION"):
        os.environ["AWS_DEFAULT_REGION"] = region  # so boto3 and CrewAI agree with us
    return dict(
        region=region, region_var=rv or "(default)", reader_model=model or DEFAULT_MODEL, reader_var=mv or "(default)",
        agent_model=agent or model or DEFAULT_MODEL, agent_var=av or "(same as reader)",
        has_key_id=bool(os.getenv("AWS_ACCESS_KEY_ID")), has_secret=bool(os.getenv("AWS_SECRET_ACCESS_KEY")))


def get_llm(role="reader", max_tokens=1024):
    """LangChain chat model on Bedrock. role: 'reader' (narrations, headings) or 'agent' (explanations, advice)."""
    from langchain_aws import ChatBedrockConverse
    s = settings()
    model = s["agent_model"] if role == "agent" else s["reader_model"]
    return ChatBedrockConverse(model=model, region_name=s["region"], temperature=0, max_tokens=max_tokens)
