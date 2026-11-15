# Autonomous Decision-Making Agent

An instructor-led, incremental implementation of the Chapter 5 autonomous decision-making agent from *30 Agents Every AI Engineer Must Build*.

## Goal

Learn how an agent repeatedly perceives its situation, decides what to do, acts through controlled tools, and evaluates the result. We will first build the smallest understandable local version using Python and Strands, then evolve it toward an enterprise-ready AWS Bedrock AgentCore deployment.

## Learning path

We will add one capability at a time and validate it before continuing:

1. Define the agent's goal and decision loop.
2. Build and run a minimal local Strands agent.
3. Add bounded tools and structured state.
4. Add automated tests and failure scenarios.
5. Add security, observability, and evaluation.
6. Provision AWS infrastructure with Terraform.
7. Deploy to Bedrock AgentCore and verify it remotely.

## Current status

- Project folder created.
- Isolated Python 3.13 environment created in `.venv`.
- No Python dependencies installed.
- No AWS resources created.

## Working agreement

Each change will be small, explained, and validated before the next change begins.
