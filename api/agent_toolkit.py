import os
from dotenv import load_dotenv
from langchain_community.agent_toolkits import GmailToolkit
from langchain_community.tools.gmail.utils import (
    build_resource_service,
    get_gmail_credentials,
)
# from langchain import hub
# from langchain.agents import AgentExecutor, create_openai_functions_agent
from langchain_openai import ChatOpenAI

load_dotenv()

# Ensure the OPENAI_API_KEY environment variable is set
api_key = os.getenv("OPENAI_API_KEY")
if not api_key:
    raise ValueError("The OPENAI_API_KEY environment variable is not set")

credentials = get_gmail_credentials(
    token_file="token.json",
    scopes=["https://mail.google.com/"],
    client_secrets_file="credentials.json",
)

api_resource = build_resource_service(
    credentials=credentials
)

toolkit = GmailToolkit(api_resource=api_resource)

# tools = toolkit.get_tools()
tools = [
    tool for tool in toolkit.get_tools()
    if tool.name in [
        "search_gmail",
        "get_gmail_message",
        "get_gmail_thread",
        "create_gmail_draft"
    ]
]

# for tool in tools:
#     print("toolname",tool.name)