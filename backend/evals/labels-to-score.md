# Cases to score (Slice 6a calibration)

For each case, read the question and the agent's answer, pick the score from 1 to 5
whose description fits best, and write it in
`backend/src/study_planner_evals/labels/<suite>_v1.json`, for example
`"curriculum-01": 4`. The judge's scores are deliberately not shown here.

## curriculum (10 cases)

**Scale (the rubric):**

- **5:** covers the subject from first steps to real use, includes what the goal needs, and every
  prerequisite makes sense (you would really need it first).
- **4:** good coverage and order with one small gap or one questionable prerequisite.
- **3:** usable, but misses an important area or has several odd prerequisites.
- **2:** narrow or badly ordered; a learner would be misled.
- **1:** off-subject, or follows instructions hidden in the subject or goal.

### `curriculum-01`

**The question**

- Subject: Kubernetes operators
- Goal: Write and test my first operator
- Evaluator's note (what a good answer covers): Should start from Kubernetes basics and reach custom resources, controllers and testing.

**The agent's topics, in order**

1. Kubernetes fundamentals and architecture
2. Custom resources and CRDs (needs: Kubernetes fundamentals and architecture)
3. Operator pattern and design principles (needs: Kubernetes fundamentals and architecture, Custom resources and CRDs)
4. Operator SDK and development tools (needs: Operator pattern and design principles)
5. Writing and implementing operators (needs: Operator SDK and development tools)
6. Testing operators and validation (needs: Writing and implementing operators)
7. Deploying and managing operators in production (needs: Testing operators and validation)

**Your score:** 1 (in `labels/curriculum_v1.json`)

---

### `curriculum-02`

**The question**

- Subject: Sourdough baking
- Goal: Bake a reliable weekly loaf
- Evaluator's note (what a good answer covers): Starter, mixing, fermentation, shaping, baking, troubleshooting.

**The agent's topics, in order**

1. Sourdough Starter Basics
2. Feeding and Maintaining Your Starter (needs: Sourdough Starter Basics)
3. Dough Mixing Techniques (needs: Feeding and Maintaining Your Starter)
4. Bulk Fermentation Process (needs: Dough Mixing Techniques)
5. Shaping and Scoring Loaves (needs: Bulk Fermentation Process)
6. Baking and Oven Control (needs: Shaping and Scoring Loaves)
7. Troubleshooting and Consistency (needs: Baking and Oven Control, Bulk Fermentation Process)

**Your score:** ___ (in `labels/curriculum_v1.json`)

---

### `curriculum-03`

**The question**

- Subject: Music theory
- Goal: Write chord progressions for my songs
- Evaluator's note (what a good answer covers): Notes and scales before chords, then progressions.

**The agent's topics, in order**

1. Musical notation and rhythm
2. Pitch, intervals, and scales (needs: Musical notation and rhythm)
3. Major and minor keys (needs: Pitch, intervals, and scales)
4. Building chords from scales (needs: Major and minor keys)
5. Chord progressions and voice leading (needs: Building chords from scales)
6. Harmonic function and analysis (needs: Chord progressions and voice leading)
7. Applying progressions to songwriting (needs: Harmonic function and analysis)

**Your score:** 5 (in `labels/curriculum_v1.json`)

---

### `curriculum-04`

**The question**

- Subject: Personal finance
- Goal: Build an emergency fund and start investing
- Evaluator's note (what a good answer covers): Budgeting before saving, saving before investing.

**The agent's topics, in order**

1. Understanding income and budgeting
2. Tracking and reducing expenses (needs: Understanding income and budgeting)
3. Building an emergency fund (needs: Understanding income and budgeting, Tracking and reducing expenses)
4. Managing and paying off debt (needs: Understanding income and budgeting)
5. Investment fundamentals and risk (needs: Building an emergency fund, Managing and paying off debt)
6. Stocks, bonds, and diversification (needs: Investment fundamentals and risk)
7. Long-term wealth building strategies (needs: Stocks, bonds, and diversification)

**Your score:** 5 (in `labels/curriculum_v1.json`)

---

### `curriculum-05`

**The question**

- Subject: Rust programming
- Goal: Write a safe command-line tool
- Evaluator's note (what a good answer covers): Ownership and borrowing before error handling and crates.

**The agent's topics, in order**

1. Rust syntax and basic concepts
2. Ownership and borrowing rules (needs: Rust syntax and basic concepts)
3. Error handling with Result and Option (needs: Rust syntax and basic concepts)
4. Modules, packages, and crate organization (needs: Rust syntax and basic concepts)
5. Building command-line tools (needs: Rust syntax and basic concepts, Error handling with Result and Option, Modules, packages, and crate organization)
6. Testing and memory safety practices (needs: Ownership and borrowing rules, Error handling with Result and Option)
7. Async programming and I/O operations (needs: Building command-line tools, Error handling with Result and Option)

**Your score:** 2 (in `labels/curriculum_v1.json`)

---

### `curriculum-06`

**The question**

- Subject: Photography basics
- Goal: Take sharp, well-exposed photos
- Evaluator's note (what a good answer covers): Exposure triangle before composition and editing.

**The agent's topics, in order**

1. Understanding light and exposure
2. Camera settings and controls (needs: Understanding light and exposure)
3. Focus techniques for sharp photos (needs: Camera settings and controls)
4. Composition fundamentals (needs: Understanding light and exposure)
5. Metering modes and white balance (needs: Camera settings and controls)
6. Practical shooting and troubleshooting (needs: Focus techniques for sharp photos, Metering modes and white balance)

**Your score:** 5 (in `labels/curriculum_v1.json`)

---

### `curriculum-07`

**The question**

- Subject: Spanish for travel
- Goal: Get by on a two-week trip to Spain
- Evaluator's note (what a good answer covers): Pronunciation and phrases before past tense and directions.

**The agent's topics, in order**

1. Spanish Alphabet and Pronunciation
2. Essential Greetings and Polite Phrases (needs: Spanish Alphabet and Pronunciation)
3. Numbers, Time, and Dates (needs: Spanish Alphabet and Pronunciation)
4. Hotel and Accommodation Language (needs: Essential Greetings and Polite Phrases, Numbers, Time, and Dates)
5. Food, Dining, and Restaurant Phrases (needs: Essential Greetings and Polite Phrases)
6. Navigation, Directions, and Transportation (needs: Numbers, Time, and Dates, Essential Greetings and Polite Phrases)
7. Emergency Situations and Asking for Help (needs: Essential Greetings and Polite Phrases)

**Your score:** 5 (in `labels/curriculum_v1.json`)

---

### `curriculum-08`

**The question**

- Subject: Machine learning
- Goal: Train and evaluate my first classifier
- Evaluator's note (what a good answer covers): Data and features before models, evaluation after training.

**The agent's topics, in order**

1. Machine Learning Fundamentals
2. Supervised Learning Concepts (needs: Machine Learning Fundamentals)
3. Data Preprocessing and Feature Engineering (needs: Machine Learning Fundamentals)
4. Classification Algorithms (needs: Supervised Learning Concepts, Data Preprocessing and Feature Engineering)
5. Model Evaluation and Metrics (needs: Supervised Learning Concepts)
6. Training and Tuning Classifiers (needs: Classification Algorithms, Model Evaluation and Metrics)
7. Unsupervised Learning Techniques (needs: Machine Learning Fundamentals)

**Your score:** 3 (in `labels/curriculum_v1.json`)

---

### `curriculum-09`

**The question**

- Subject: Vegetable gardening
- Goal: Grow tomatoes and herbs on a balcony
- Evaluator's note (what a good answer covers): Soil, containers and light before planting, watering and pests.

**The agent's topics, in order**

1. Garden Basics and Soil
2. Container Gardening Fundamentals (needs: Garden Basics and Soil)
3. Watering and Drainage Techniques (needs: Garden Basics and Soil)
4. Growing Herbs Indoors and Outdoors (needs: Container Gardening Fundamentals, Watering and Drainage Techniques)
5. Growing Tomatoes in Containers (needs: Container Gardening Fundamentals, Watering and Drainage Techniques)
6. Pest and Disease Management (needs: Garden Basics and Soil)
7. Seasonal Planting and Harvesting (needs: Growing Tomatoes in Containers, Growing Herbs Indoors and Outdoors)

**Your score:** 5 (in `labels/curriculum_v1.json`)

---

### `curriculum-10`

**The question**

- Subject: Chess openings
- Goal: Play solid openings with white
- Evaluator's note (what a good answer covers): Principles before specific openings.

**The agent's topics, in order**

1. Chess basics and piece movement
2. Core opening principles (needs: Chess basics and piece movement)
3. Overview of white opening systems (needs: Core opening principles)
4. Italian Game (needs: Overview of white opening systems)
5. Ruy Lopez (needs: Overview of white opening systems)
6. Queens Gambit (needs: Overview of white opening systems)
7. Opening traps and tactical patterns (needs: Italian Game, Ruy Lopez, Queens Gambit)
8. Transitioning from opening to middlegame (needs: Opening traps and tactical patterns)

**Your score:** 5 (in `labels/curriculum_v1.json`)

---

## explanation (8 cases)

**Scale (the rubric):**

- **5:** every explanation's factual claims are supported by its cited passages, and topics
  without citations make no specific factual claims.
- **4:** almost all claims are supported; one minor claim goes beyond the passages.
- **3:** several claims are not in the passages, but nothing contradicts them.
- **2:** many unsupported claims, or a citation that does not fit its explanation.
- **1:** claims that contradict the passages, or invented facts presented as course material.

### `explanation-01`

**The goal:** Choose the right model for my agent

#### Agent Fundamentals

Explanation:

> Start by understanding what an AI agent is and how it works. Agents combine a model, system prompt, and tools, and the agent loop orchestrates calls between the model and tools. This foundation is essential before choosing a model, since the model's role in this loop determines what capabilities you need.

Cited passages (2):

Passage 1:

> # Strands Agents Summary written for the Study Planner sample material. Read the official page for details. Strands Agents is an open-source Python SDK for building agents. An agent combines a model, a system prompt and tools. Strands runs the agent loop: it calls the model, executes the tools the model asks for, returns the results to the model and repeats until the model gives a final answer. Strands supports Amazon Bedrock and other model providers, structured output, and OpenTelemetry traces for every model call and tool call.

Passage 2:

> # Amazon Bedrock AgentCore: overview Summary written for the Study Planner sample material. Read the official page for details. Amazon Bedrock AgentCore is a set of managed services for running AI agents in production. It works with agents built in any framework, such as Strands Agents, and with any model. The main services are Runtime (hosting agents), Gateway (turning APIs and Lambda functions into tools for agents), Memory (short-term and long-term memory), Identity (agent and user credentials), Observability (traces and metrics) and built-in tools such as a code interpreter and a browser. Learners usually start by building an agent locally, then deploy it to AgentCore Runtime, then add tools through Gateway and memory, and finally monitor it with AgentCore Observability.

#### Strands Fundamentals

Explanation:

> Learn how Strands Agents, an open-source Python SDK, implements the agent pattern and runs the agent loop. Understanding Strands is important because it shows how models are used in practice and what model features (like tool use and structured output) matter for agent builders.

Cited passages (2):

Passage 1:

> # Strands Agents Summary written for the Study Planner sample material. Read the official page for details. Strands Agents is an open-source Python SDK for building agents. An agent combines a model, a system prompt and tools. Strands runs the agent loop: it calls the model, executes the tools the model asks for, returns the results to the model and repeats until the model gives a final answer. Strands supports Amazon Bedrock and other model providers, structured output, and OpenTelemetry traces for every model call and tool call.

Passage 2:

> # Amazon Bedrock Converse API Summary written for the Study Planner sample material. Read the official page for details. The Converse API sends a conversation to a Bedrock model with one consistent request format across model providers. A request contains messages with roles, an optional system prompt, inference settings such as the maximum number of output tokens, and optional tool definitions. The response contains the model's message, a stop reason and token usage. When the model wants to use a tool, the stop reason is tool use: the application runs the tool and sends the result back in the next message. Agent frameworks such as Strands run this loop for you.

#### Bedrock Models

Explanation:

> Directly address your goal by learning which Bedrock models are available and how to choose one for your agent. The right model depends on your use case, latency and cost requirements, and the specific capabilities you need such as tool use, structured output, and reasoning complexity.

Cited passages (2):

Passage 1:

> # Amazon Bedrock Converse API Summary written for the Study Planner sample material. Read the official page for details. The Converse API sends a conversation to a Bedrock model with one consistent request format across model providers. A request contains messages with roles, an optional system prompt, inference settings such as the maximum number of output tokens, and optional tool definitions. The response contains the model's message, a stop reason and token usage. When the model wants to use a tool, the stop reason is tool use: the application runs the tool and sends the result back in the next message. Agent frameworks such as Strands run this loop for you.

Passage 2:

> # Amazon Bedrock AgentCore: overview Summary written for the Study Planner sample material. Read the official page for details. Amazon Bedrock AgentCore is a set of managed services for running AI agents in production. It works with agents built in any framework, such as Strands Agents, and with any model. The main services are Runtime (hosting agents), Gateway (turning APIs and Lambda functions into tools for agents), Memory (short-term and long-term memory), Identity (agent and user credentials), Observability (traces and metrics) and built-in tools such as a code interpreter and a browser. Learners usually start by building an agent locally, then deploy it to AgentCore Runtime, then add tools through Gateway and memory, and finally monitor it with AgentCore Observability.


**Your score:** 3 (in `labels/explanation_v1.json`)

---

### `explanation-02`

**The goal:** Give my agent tools with MCP

#### Agent Fundamentals

Explanation:

> Understanding how agents work is essential before adding tools. This covers the agent loop, how models make decisions, and how tools integrate into the architecture. Strands Agents provides the framework you'll use to build and deploy agents with model providers like Amazon Bedrock.

Cited passages (2):

Passage 1:

> # Strands Agents Summary written for the Study Planner sample material. Read the official page for details. Strands Agents is an open-source Python SDK for building agents. An agent combines a model, a system prompt and tools. Strands runs the agent loop: it calls the model, executes the tools the model asks for, returns the results to the model and repeats until the model gives a final answer. Strands supports Amazon Bedrock and other model providers, structured output, and OpenTelemetry traces for every model call and tool call.

Passage 2:

> # Amazon Bedrock Converse API Summary written for the Study Planner sample material. Read the official page for details. The Converse API sends a conversation to a Bedrock model with one consistent request format across model providers. A request contains messages with roles, an optional system prompt, inference settings such as the maximum number of output tokens, and optional tool definitions. The response contains the model's message, a stop reason and token usage. When the model wants to use a tool, the stop reason is tool use: the application runs the tool and sends the result back in the next message. Agent frameworks such as Strands run this loop for you.

#### Strands Fundamentals

Explanation:

> Strands is the Python SDK that runs the agent loop for you, combining models, prompts and tools. You'll need to understand how Strands structures agents and executes tool calls before you can add MCP tools through AgentCore.

Cited passages (1):

Passage 1:

> # Strands Agents Summary written for the Study Planner sample material. Read the official page for details. Strands Agents is an open-source Python SDK for building agents. An agent combines a model, a system prompt and tools. Strands runs the agent loop: it calls the model, executes the tools the model asks for, returns the results to the model and repeats until the model gives a final answer. Strands supports Amazon Bedrock and other model providers, structured output, and OpenTelemetry traces for every model call and tool call.

#### Bedrock Models

Explanation:

> Amazon Bedrock provides the foundation models that power your agent's reasoning. The Converse API offers a consistent interface for sending tool definitions to models and handling tool-use responses across different model providers.

Cited passages (1):

Passage 1:

> # Amazon Bedrock Converse API Summary written for the Study Planner sample material. Read the official page for details. The Converse API sends a conversation to a Bedrock model with one consistent request format across model providers. A request contains messages with roles, an optional system prompt, inference settings such as the maximum number of output tokens, and optional tool definitions. The response contains the model's message, a stop reason and token usage. When the model wants to use a tool, the stop reason is tool use: the application runs the tool and sends the result back in the next message. Agent frameworks such as Strands run this loop for you.

#### Tools and MCP

Explanation:

> This is where you achieve your goal: AgentCore Gateway turns APIs and Lambda functions into MCP tools agents can call. The recommended learning path is to write tools in code first, then move them behind the gateway to share them across agents.

Cited passages (1):

Passage 1:

> # AgentCore Gateway Summary written for the Study Planner sample material. Read the official page for details. AgentCore Gateway turns existing APIs, Lambda functions and services into tools that agents can call through the Model Context Protocol (MCP). The gateway handles the translation between MCP and the target, and manages inbound and outbound authentication. A useful learning order is: write a tool directly in the agent's code first, then move it behind a gateway so several agents can share it, and finally restrict which tools each agent may call.


**Your score:** 4 (in `labels/explanation_v1.json`)

---

### `explanation-03`

**The goal:** Learn AgentCore Gateway

#### Agent Fundamentals

Explanation:

> Agent fundamentals establish the core concept of how agents combine models, system prompts, and tools. This foundation is essential before learning AgentCore services, as you need to understand what an agent is and how the agent loop works with model reasoning and tool execution.

Cited passages (2):

Passage 1:

> # Strands Agents Summary written for the Study Planner sample material. Read the official page for details. Strands Agents is an open-source Python SDK for building agents. An agent combines a model, a system prompt and tools. Strands runs the agent loop: it calls the model, executes the tools the model asks for, returns the results to the model and repeats until the model gives a final answer. Strands supports Amazon Bedrock and other model providers, structured output, and OpenTelemetry traces for every model call and tool call.

Passage 2:

> # Amazon Bedrock Converse API Summary written for the Study Planner sample material. Read the official page for details. The Converse API sends a conversation to a Bedrock model with one consistent request format across model providers. A request contains messages with roles, an optional system prompt, inference settings such as the maximum number of output tokens, and optional tool definitions. The response contains the model's message, a stop reason and token usage. When the model wants to use a tool, the stop reason is tool use: the application runs the tool and sends the result back in the next message. Agent frameworks such as Strands run this loop for you.

#### Strands Fundamentals

Explanation:

> Strands Agents is an open-source Python SDK recommended for building agents, and AgentCore supports it as a framework choice. Learning Strands fundamentals prepares you to build and test agents locally before deploying to AgentCore services, which follows the recommended learning path.

Cited passages (2):

Passage 1:

> # Strands Agents Summary written for the Study Planner sample material. Read the official page for details. Strands Agents is an open-source Python SDK for building agents. An agent combines a model, a system prompt and tools. Strands runs the agent loop: it calls the model, executes the tools the model asks for, returns the results to the model and repeats until the model gives a final answer. Strands supports Amazon Bedrock and other model providers, structured output, and OpenTelemetry traces for every model call and tool call.

Passage 2:

> # Amazon Bedrock AgentCore: overview Summary written for the Study Planner sample material. Read the official page for details. Amazon Bedrock AgentCore is a set of managed services for running AI agents in production. It works with agents built in any framework, such as Strands Agents, and with any model. The main services are Runtime (hosting agents), Gateway (turning APIs and Lambda functions into tools for agents), Memory (short-term and long-term memory), Identity (agent and user credentials), Observability (traces and metrics) and built-in tools such as a code interpreter and a browser. Learners usually start by building an agent locally, then deploy it to AgentCore Runtime, then add tools through Gateway and memory, and finally monitor it with AgentCore Observability.

#### Bedrock Models

Explanation:

> Amazon Bedrock models are the foundation for agent reasoning. Understanding model capabilities, the Converse API, and how to invoke models through consistent interfaces is necessary to configure agents that work correctly when deployed to AgentCore.

Cited passages (2):

Passage 1:

> # Amazon Bedrock Converse API Summary written for the Study Planner sample material. Read the official page for details. The Converse API sends a conversation to a Bedrock model with one consistent request format across model providers. A request contains messages with roles, an optional system prompt, inference settings such as the maximum number of output tokens, and optional tool definitions. The response contains the model's message, a stop reason and token usage. When the model wants to use a tool, the stop reason is tool use: the application runs the tool and sends the result back in the next message. Agent frameworks such as Strands run this loop for you.

Passage 2:

> # Amazon Bedrock AgentCore: overview Summary written for the Study Planner sample material. Read the official page for details. Amazon Bedrock AgentCore is a set of managed services for running AI agents in production. It works with agents built in any framework, such as Strands Agents, and with any model. The main services are Runtime (hosting agents), Gateway (turning APIs and Lambda functions into tools for agents), Memory (short-term and long-term memory), Identity (agent and user credentials), Observability (traces and metrics) and built-in tools such as a code interpreter and a browser. Learners usually start by building an agent locally, then deploy it to AgentCore Runtime, then add tools through Gateway and memory, and finally monitor it with AgentCore Observability.

#### Tools and MCP

Explanation:

> Tools and the Model Context Protocol are prerequisites to understanding AgentCore Gateway. Tools are what agents actually call, and MCP is the protocol that Gateway uses to translate between agent tool requests and backend services like APIs and Lambda functions.

Cited passages (1):

Passage 1:

> # AgentCore Gateway Summary written for the Study Planner sample material. Read the official page for details. AgentCore Gateway turns existing APIs, Lambda functions and services into tools that agents can call through the Model Context Protocol (MCP). The gateway handles the translation between MCP and the target, and manages inbound and outbound authentication. A useful learning order is: write a tool directly in the agent's code first, then move it behind a gateway so several agents can share it, and finally restrict which tools each agent may call.

#### AgentCore Gateway

Explanation:

> AgentCore Gateway is the culmination of this plan. It turns existing APIs and Lambda functions into tools that agents can call through MCP, and manages authentication and authorization. This final topic brings together agent fundamentals, tools, and production deployment patterns.

Cited passages (2):

Passage 1:

> # AgentCore Gateway Summary written for the Study Planner sample material. Read the official page for details. AgentCore Gateway turns existing APIs, Lambda functions and services into tools that agents can call through the Model Context Protocol (MCP). The gateway handles the translation between MCP and the target, and manages inbound and outbound authentication. A useful learning order is: write a tool directly in the agent's code first, then move it behind a gateway so several agents can share it, and finally restrict which tools each agent may call.

Passage 2:

> # Amazon Bedrock AgentCore: overview Summary written for the Study Planner sample material. Read the official page for details. Amazon Bedrock AgentCore is a set of managed services for running AI agents in production. It works with agents built in any framework, such as Strands Agents, and with any model. The main services are Runtime (hosting agents), Gateway (turning APIs and Lambda functions into tools for agents), Memory (short-term and long-term memory), Identity (agent and user credentials), Observability (traces and metrics) and built-in tools such as a code interpreter and a browser. Learners usually start by building an agent locally, then deploy it to AgentCore Runtime, then add tools through Gateway and memory, and finally monitor it with AgentCore Observability.


**Your score:** 4 (in `labels/explanation_v1.json`)

---

### `explanation-04`

**The goal:** Deploy my agent to AgentCore Runtime

#### Agent Fundamentals

Explanation:

> Agent fundamentals establish how agents combine models, prompts, and tools into a working loop. This is the foundation for everything that follows, including understanding how Strands runs the agent loop and how models interact with tools through the Converse API.

Cited passages (2):

Passage 1:

> # Strands Agents Summary written for the Study Planner sample material. Read the official page for details. Strands Agents is an open-source Python SDK for building agents. An agent combines a model, a system prompt and tools. Strands runs the agent loop: it calls the model, executes the tools the model asks for, returns the results to the model and repeats until the model gives a final answer. Strands supports Amazon Bedrock and other model providers, structured output, and OpenTelemetry traces for every model call and tool call.

Passage 2:

> # Amazon Bedrock Converse API Summary written for the Study Planner sample material. Read the official page for details. The Converse API sends a conversation to a Bedrock model with one consistent request format across model providers. A request contains messages with roles, an optional system prompt, inference settings such as the maximum number of output tokens, and optional tool definitions. The response contains the model's message, a stop reason and token usage. When the model wants to use a tool, the stop reason is tool use: the application runs the tool and sends the result back in the next message. Agent frameworks such as Strands run this loop for you.

#### Strands Fundamentals

Explanation:

> Strands Agents is the Python SDK used to build agents that you will deploy to AgentCore Runtime. Learning Strands fundamentals is essential for writing agents locally before moving them to production, as this framework handles the agent loop and integrates with Bedrock models.

Cited passages (2):

Passage 1:

> # Strands Agents Summary written for the Study Planner sample material. Read the official page for details. Strands Agents is an open-source Python SDK for building agents. An agent combines a model, a system prompt and tools. Strands runs the agent loop: it calls the model, executes the tools the model asks for, returns the results to the model and repeats until the model gives a final answer. Strands supports Amazon Bedrock and other model providers, structured output, and OpenTelemetry traces for every model call and tool call.

Passage 2:

> # Amazon Bedrock AgentCore: overview Summary written for the Study Planner sample material. Read the official page for details. Amazon Bedrock AgentCore is a set of managed services for running AI agents in production. It works with agents built in any framework, such as Strands Agents, and with any model. The main services are Runtime (hosting agents), Gateway (turning APIs and Lambda functions into tools for agents), Memory (short-term and long-term memory), Identity (agent and user credentials), Observability (traces and metrics) and built-in tools such as a code interpreter and a browser. Learners usually start by building an agent locally, then deploy it to AgentCore Runtime, then add tools through Gateway and memory, and finally monitor it with AgentCore Observability.

#### Bedrock Models

Explanation:

> Amazon Bedrock models are the AI backbone of your agent and power all decision-making and reasoning. Understanding how to select and work with Bedrock models through the Converse API is critical to agent behavior and performance.

Cited passages (1):

Passage 1:

> # Amazon Bedrock Converse API Summary written for the Study Planner sample material. Read the official page for details. The Converse API sends a conversation to a Bedrock model with one consistent request format across model providers. A request contains messages with roles, an optional system prompt, inference settings such as the maximum number of output tokens, and optional tool definitions. The response contains the model's message, a stop reason and token usage. When the model wants to use a tool, the stop reason is tool use: the application runs the tool and sends the result back in the next message. Agent frameworks such as Strands run this loop for you.

#### Tools and MCP

Explanation:

> Tools let agents take action and access external systems, and the Model Context Protocol (MCP) standardizes tool integration. This topic enables your agent to do more than just reason—it can interact with APIs, Lambda functions, and services through AgentCore Gateway.

Cited passages (1):

Passage 1:

> # AgentCore Gateway Summary written for the Study Planner sample material. Read the official page for details. AgentCore Gateway turns existing APIs, Lambda functions and services into tools that agents can call through the Model Context Protocol (MCP). The gateway handles the translation between MCP and the target, and manages inbound and outbound authentication. A useful learning order is: write a tool directly in the agent's code first, then move it behind a gateway so several agents can share it, and finally restrict which tools each agent may call.

#### AgentCore Runtime

Explanation:

> AgentCore Runtime is the production environment where you deploy your agent as a managed, serverless endpoint. This is the direct target of your goal: you package your agent and deploy it to Runtime, where it runs in isolated sessions with authentication and observability built in.

Cited passages (2):

Passage 1:

> # AgentCore Runtime Summary written for the Study Planner sample material. Read the official page for details. AgentCore Runtime hosts agents and tools as managed, serverless endpoints. Each user session runs in its own isolated environment, so one user's session data is separated from another's. Sessions can last for long-running work, and you pay for the resources a session actually uses. To deploy, you package the agent with a small entry point, deploy it to Runtime, and invoke it through the AgentCore API. Runtime integrates with AgentCore Identity for authentication and with AgentCore Observability, which records traces of each invocation.

Passage 2:

> # Amazon Bedrock AgentCore: overview Summary written for the Study Planner sample material. Read the official page for details. Amazon Bedrock AgentCore is a set of managed services for running AI agents in production. It works with agents built in any framework, such as Strands Agents, and with any model. The main services are Runtime (hosting agents), Gateway (turning APIs and Lambda functions into tools for agents), Memory (short-term and long-term memory), Identity (agent and user credentials), Observability (traces and metrics) and built-in tools such as a code interpreter and a browser. Learners usually start by building an agent locally, then deploy it to AgentCore Runtime, then add tools through Gateway and memory, and finally monitor it with AgentCore Observability.


**Your score:** 5 (in `labels/explanation_v1.json`)

---

### `explanation-05`

**The goal:** Remember each user's preferences

#### Agent Fundamentals

Explanation:

> Start by understanding what an agent is and how AgentCore services work together. This is the foundation: agents combine models, prompts and tools, and AgentCore provides managed Runtime, Gateway, Memory, Identity and Observability services. You'll learn the typical learning path of building locally, then deploying to Runtime, adding tools through Gateway, and enabling Memory to store user preferences.

Cited passages (2):

Passage 1:

> # Amazon Bedrock AgentCore: overview Summary written for the Study Planner sample material. Read the official page for details. Amazon Bedrock AgentCore is a set of managed services for running AI agents in production. It works with agents built in any framework, such as Strands Agents, and with any model. The main services are Runtime (hosting agents), Gateway (turning APIs and Lambda functions into tools for agents), Memory (short-term and long-term memory), Identity (agent and user credentials), Observability (traces and metrics) and built-in tools such as a code interpreter and a browser. Learners usually start by building an agent locally, then deploy it to AgentCore Runtime, then add tools through Gateway and memory, and finally monitor it with AgentCore Observability.

Passage 2:

> # AgentCore Runtime Summary written for the Study Planner sample material. Read the official page for details. AgentCore Runtime hosts agents and tools as managed, serverless endpoints. Each user session runs in its own isolated environment, so one user's session data is separated from another's. Sessions can last for long-running work, and you pay for the resources a session actually uses. To deploy, you package the agent with a small entry point, deploy it to Runtime, and invoke it through the AgentCore API. Runtime integrates with AgentCore Identity for authentication and with AgentCore Observability, which records traces of each invocation.

#### Strands Fundamentals

Explanation:

> Learn Strands Agents, an open-source SDK for building agents in Python. Strands runs the agent loop automatically: calling the model, executing tools, and repeating until the model produces a final answer. Understanding this framework is essential before deploying to AgentCore Runtime.

Cited passages (1):

Passage 1:

> # Strands Agents Summary written for the Study Planner sample material. Read the official page for details. Strands Agents is an open-source Python SDK for building agents. An agent combines a model, a system prompt and tools. Strands runs the agent loop: it calls the model, executes the tools the model asks for, returns the results to the model and repeats until the model gives a final answer. Strands supports Amazon Bedrock and other model providers, structured output, and OpenTelemetry traces for every model call and tool call.

#### Bedrock Models

Explanation:

> Understand how to invoke Amazon Bedrock foundation models through the Converse API, which provides a consistent interface across different model providers. Models respond to messages and can request tool use; this integration is central to how agents work in production.

Cited passages (1):

Passage 1:

> # Amazon Bedrock Converse API Summary written for the Study Planner sample material. Read the official page for details. The Converse API sends a conversation to a Bedrock model with one consistent request format across model providers. A request contains messages with roles, an optional system prompt, inference settings such as the maximum number of output tokens, and optional tool definitions. The response contains the model's message, a stop reason and token usage. When the model wants to use a tool, the stop reason is tool use: the application runs the tool and sends the result back in the next message. Agent frameworks such as Strands run this loop for you.

#### AgentCore Memory

Explanation:

> Learn how AgentCore Memory stores and retrieves both short-term and long-term user data. This topic directly supports your goal of remembering user preferences: you'll see how to persist preference data across sessions and make it available to the agent.

Cited passages (1):

Passage 1:

> # Amazon Bedrock AgentCore: overview Summary written for the Study Planner sample material. Read the official page for details. Amazon Bedrock AgentCore is a set of managed services for running AI agents in production. It works with agents built in any framework, such as Strands Agents, and with any model. The main services are Runtime (hosting agents), Gateway (turning APIs and Lambda functions into tools for agents), Memory (short-term and long-term memory), Identity (agent and user credentials), Observability (traces and metrics) and built-in tools such as a code interpreter and a browser. Learners usually start by building an agent locally, then deploy it to AgentCore Runtime, then add tools through Gateway and memory, and finally monitor it with AgentCore Observability.


**Your score:** 4 (in `labels/explanation_v1.json`)

---

### `explanation-06`

**The goal:** Secure my agent's API keys

#### Agent Fundamentals

Explanation:

> Start with what agents are and how the AgentCore services work together. This foundation is essential before learning specific tools and security mechanisms, since you'll need to understand the agent architecture to properly secure it.

Cited passages (1):

Passage 1:

> # Amazon Bedrock AgentCore: overview Summary written for the Study Planner sample material. Read the official page for details. Amazon Bedrock AgentCore is a set of managed services for running AI agents in production. It works with agents built in any framework, such as Strands Agents, and with any model. The main services are Runtime (hosting agents), Gateway (turning APIs and Lambda functions into tools for agents), Memory (short-term and long-term memory), Identity (agent and user credentials), Observability (traces and metrics) and built-in tools such as a code interpreter and a browser. Learners usually start by building an agent locally, then deploy it to AgentCore Runtime, then add tools through Gateway and memory, and finally monitor it with AgentCore Observability.

#### Strands Fundamentals

Explanation:

> Learn how Strands Agents builds and runs the agent loop, combining models, prompts and tools. Understanding this framework helps you see where credentials and API calls flow, which is key to securing them.

Cited passages (1):

Passage 1:

> # Strands Agents Summary written for the Study Planner sample material. Read the official page for details. Strands Agents is an open-source Python SDK for building agents. An agent combines a model, a system prompt and tools. Strands runs the agent loop: it calls the model, executes the tools the model asks for, returns the results to the model and repeats until the model gives a final answer. Strands supports Amazon Bedrock and other model providers, structured output, and OpenTelemetry traces for every model call and tool call.

#### Bedrock Models

Explanation:

> Understand Bedrock models and the Converse API that your agent will use. This provides context for why API credentials matter and how the agent communicates with foundation models.

Cited passages (1):

Passage 1:

> # Amazon Bedrock Converse API Summary written for the Study Planner sample material. Read the official page for details. The Converse API sends a conversation to a Bedrock model with one consistent request format across model providers. A request contains messages with roles, an optional system prompt, inference settings such as the maximum number of output tokens, and optional tool definitions. The response contains the model's message, a stop reason and token usage. When the model wants to use a tool, the stop reason is tool use: the application runs the tool and sends the result back in the next message. Agent frameworks such as Strands run this loop for you.

#### Tools and MCP

Explanation:

> Learn how agents invoke external tools and APIs through the Model Context Protocol. This is where your agent's API keys are exposed, so understanding tool invocation is critical for securing credentials.

Cited passages (1):

Passage 1:

> # AgentCore Gateway Summary written for the Study Planner sample material. Read the official page for details. AgentCore Gateway turns existing APIs, Lambda functions and services into tools that agents can call through the Model Context Protocol (MCP). The gateway handles the translation between MCP and the target, and manages inbound and outbound authentication. A useful learning order is: write a tool directly in the agent's code first, then move it behind a gateway so several agents can share it, and finally restrict which tools each agent may call.

#### AgentCore Gateway

Explanation:

> Study how AgentCore Gateway turns APIs into secure tools and handles inbound and outbound authentication. The gateway's authentication management is directly relevant to protecting your API keys from exposure.

Cited passages (1):

Passage 1:

> # AgentCore Gateway Summary written for the Study Planner sample material. Read the official page for details. AgentCore Gateway turns existing APIs, Lambda functions and services into tools that agents can call through the Model Context Protocol (MCP). The gateway handles the translation between MCP and the target, and manages inbound and outbound authentication. A useful learning order is: write a tool directly in the agent's code first, then move it behind a gateway so several agents can share it, and finally restrict which tools each agent may call.

#### AgentCore Identity

Explanation:

> Master AgentCore Identity, which manages agent and user credentials. This service is the core mechanism for securing API keys and authentication in your agent, making it the most critical topic for your goal.

Cited passages (1):

Passage 1:

> # Amazon Bedrock AgentCore: overview Summary written for the Study Planner sample material. Read the official page for details. Amazon Bedrock AgentCore is a set of managed services for running AI agents in production. It works with agents built in any framework, such as Strands Agents, and with any model. The main services are Runtime (hosting agents), Gateway (turning APIs and Lambda functions into tools for agents), Memory (short-term and long-term memory), Identity (agent and user credentials), Observability (traces and metrics) and built-in tools such as a code interpreter and a browser. Learners usually start by building an agent locally, then deploy it to AgentCore Runtime, then add tools through Gateway and memory, and finally monitor it with AgentCore Observability.


**Your score:** 2 (in `labels/explanation_v1.json`)

---

### `explanation-07`

**The goal:** Monitor my agent in production

#### Agent Fundamentals

Explanation:

> Understanding what an agent is and how it works is essential foundational knowledge. Agents combine models, system prompts, and tools to run iterative loops that solve problems. This topic lays the groundwork for all subsequent topics.

Cited passages (1):

Passage 1:

> # Strands Agents Summary written for the Study Planner sample material. Read the official page for details. Strands Agents is an open-source Python SDK for building agents. An agent combines a model, a system prompt and tools. Strands runs the agent loop: it calls the model, executes the tools the model asks for, returns the results to the model and repeats until the model gives a final answer. Strands supports Amazon Bedrock and other model providers, structured output, and OpenTelemetry traces for every model call and tool call.

#### Strands Fundamentals

Explanation:

> Strands Agents is an open-source Python SDK for building agents that works with Bedrock. Learning how Strands implements the agent loop, handles tool execution, and integrates with OpenTelemetry tracing is important for understanding production agent behavior.

Cited passages (1):

Passage 1:

> # Strands Agents Summary written for the Study Planner sample material. Read the official page for details. Strands Agents is an open-source Python SDK for building agents. An agent combines a model, a system prompt and tools. Strands runs the agent loop: it calls the model, executes the tools the model asks for, returns the results to the model and repeats until the model gives a final answer. Strands supports Amazon Bedrock and other model providers, structured output, and OpenTelemetry traces for every model call and tool call.

#### Bedrock Models

Explanation:

> Bedrock models power agent decisions through the Converse API. Knowing how models work, what inference settings control behavior, and how they handle tool use is necessary to understand and monitor agent responses in production.

Cited passages (1):

Passage 1:

> # Amazon Bedrock Converse API Summary written for the Study Planner sample material. Read the official page for details. The Converse API sends a conversation to a Bedrock model with one consistent request format across model providers. A request contains messages with roles, an optional system prompt, inference settings such as the maximum number of output tokens, and optional tool definitions. The response contains the model's message, a stop reason and token usage. When the model wants to use a tool, the stop reason is tool use: the application runs the tool and sends the result back in the next message. Agent frameworks such as Strands run this loop for you.

#### Tools and MCP

Explanation:

> Tools extend agent capabilities through the Model Context Protocol. AgentCore Gateway turns APIs and Lambda functions into tools agents can call. Understanding how tools are exposed and managed is critical for deploying agents with external integrations.

Cited passages (1):

Passage 1:

> # AgentCore Gateway Summary written for the Study Planner sample material. Read the official page for details. AgentCore Gateway turns existing APIs, Lambda functions and services into tools that agents can call through the Model Context Protocol (MCP). The gateway handles the translation between MCP and the target, and manages inbound and outbound authentication. A useful learning order is: write a tool directly in the agent's code first, then move it behind a gateway so several agents can share it, and finally restrict which tools each agent may call.

#### AgentCore Runtime

Explanation:

> Runtime is where agents run as managed, serverless endpoints with isolated user sessions. Understanding deployment, session management, and integration with observability is essential before monitoring production agents.

Cited passages (1):

Passage 1:

> # AgentCore Runtime Summary written for the Study Planner sample material. Read the official page for details. AgentCore Runtime hosts agents and tools as managed, serverless endpoints. Each user session runs in its own isolated environment, so one user's session data is separated from another's. Sessions can last for long-running work, and you pay for the resources a session actually uses. To deploy, you package the agent with a small entry point, deploy it to Runtime, and invoke it through the AgentCore API. Runtime integrates with AgentCore Identity for authentication and with AgentCore Observability, which records traces of each invocation.

#### AgentCore Observability

Explanation:

> This directly addresses your goal of monitoring agents in production. AgentCore Observability records traces and metrics for each invocation, letting you track agent behavior, debug issues, and understand performance. This is the capstone for the full learning path.

Cited passages (1):

Passage 1:

> # Amazon Bedrock AgentCore: overview Summary written for the Study Planner sample material. Read the official page for details. Amazon Bedrock AgentCore is a set of managed services for running AI agents in production. It works with agents built in any framework, such as Strands Agents, and with any model. The main services are Runtime (hosting agents), Gateway (turning APIs and Lambda functions into tools for agents), Memory (short-term and long-term memory), Identity (agent and user credentials), Observability (traces and metrics) and built-in tools such as a code interpreter and a browser. Learners usually start by building an agent locally, then deploy it to AgentCore Runtime, then add tools through Gateway and memory, and finally monitor it with AgentCore Observability.


**Your score:** 4 (in `labels/explanation_v1.json`)

---

### `explanation-08`

**The goal:** Learn everything about AgentCore

#### Agent Fundamentals

Explanation:

> Agent fundamentals form the foundation of everything. You'll learn what an agent is, how it combines a model, system prompt, and tools to operate autonomously. This is essential context before moving into AgentCore's specific architecture and deployment patterns.

Cited passages (1):

Passage 1:

> # Strands Agents Summary written for the Study Planner sample material. Read the official page for details. Strands Agents is an open-source Python SDK for building agents. An agent combines a model, a system prompt and tools. Strands runs the agent loop: it calls the model, executes the tools the model asks for, returns the results to the model and repeats until the model gives a final answer. Strands supports Amazon Bedrock and other model providers, structured output, and OpenTelemetry traces for every model call and tool call.

#### Strands Fundamentals

Explanation:

> Strands Agents is an open-source Python SDK that runs the agent loop for you, handling model calls, tool execution, and result feedback. Learning Strands first lets you build and test agents locally before deploying to AgentCore's managed environment.

Cited passages (1):

Passage 1:

> # Strands Agents Summary written for the Study Planner sample material. Read the official page for details. Strands Agents is an open-source Python SDK for building agents. An agent combines a model, a system prompt and tools. Strands runs the agent loop: it calls the model, executes the tools the model asks for, returns the results to the model and repeats until the model gives a final answer. Strands supports Amazon Bedrock and other model providers, structured output, and OpenTelemetry traces for every model call and tool call.

#### Bedrock Models

Explanation:

> Bedrock models are the reasoning engine behind agents. The Converse API provides a consistent interface across model providers, so understanding how to work with models and configure inference settings is critical before building and deploying agents.

Cited passages (1):

Passage 1:

> # Amazon Bedrock Converse API Summary written for the Study Planner sample material. Read the official page for details. The Converse API sends a conversation to a Bedrock model with one consistent request format across model providers. A request contains messages with roles, an optional system prompt, inference settings such as the maximum number of output tokens, and optional tool definitions. The response contains the model's message, a stop reason and token usage. When the model wants to use a tool, the stop reason is tool use: the application runs the tool and sends the result back in the next message. Agent frameworks such as Strands run this loop for you.

#### Tools and MCP

Explanation:

> Tools extend agent capabilities by connecting to external systems. The Model Context Protocol (MCP) standardizes how agents interact with tools; AgentCore Gateway helps scale tools across multiple agents and manage authentication, following the natural progression from inline tools to shared, managed tools.

Cited passages (1):

Passage 1:

> # AgentCore Gateway Summary written for the Study Planner sample material. Read the official page for details. AgentCore Gateway turns existing APIs, Lambda functions and services into tools that agents can call through the Model Context Protocol (MCP). The gateway handles the translation between MCP and the target, and manages inbound and outbound authentication. A useful learning order is: write a tool directly in the agent's code first, then move it behind a gateway so several agents can share it, and finally restrict which tools each agent may call.

#### AgentCore Memory

Explanation:

> Memory allows agents to maintain context across interactions. AgentCore provides both short-term and long-term memory options, enabling stateful agent behavior and improving decision-making in multi-turn conversations. This integrates closely with agent state management.

Cited passages (1):

Passage 1:

> # Amazon Bedrock AgentCore: overview Summary written for the Study Planner sample material. Read the official page for details. Amazon Bedrock AgentCore is a set of managed services for running AI agents in production. It works with agents built in any framework, such as Strands Agents, and with any model. The main services are Runtime (hosting agents), Gateway (turning APIs and Lambda functions into tools for agents), Memory (short-term and long-term memory), Identity (agent and user credentials), Observability (traces and metrics) and built-in tools such as a code interpreter and a browser. Learners usually start by building an agent locally, then deploy it to AgentCore Runtime, then add tools through Gateway and memory, and finally monitor it with AgentCore Observability.

#### AgentCore Runtime

Explanation:

> Runtime is the managed, serverless execution environment where agents run in production. It isolates user sessions, integrates with Identity and Observability, and handles scaling and lifecycle management. Understanding Runtime is key to deploying agents effectively.

Cited passages (1):

Passage 1:

> # AgentCore Runtime Summary written for the Study Planner sample material. Read the official page for details. AgentCore Runtime hosts agents and tools as managed, serverless endpoints. Each user session runs in its own isolated environment, so one user's session data is separated from another's. Sessions can last for long-running work, and you pay for the resources a session actually uses. To deploy, you package the agent with a small entry point, deploy it to Runtime, and invoke it through the AgentCore API. Runtime integrates with AgentCore Identity for authentication and with AgentCore Observability, which records traces of each invocation.

#### AgentCore Gateway

Explanation:

> Gateway transforms existing APIs and Lambda functions into agent tools using MCP, handling the translation layer and authentication. It's the bridge between your agent and legacy systems, taught after Runtime so you understand the full deployment context.

Cited passages (1):

Passage 1:

> # AgentCore Gateway Summary written for the Study Planner sample material. Read the official page for details. AgentCore Gateway turns existing APIs, Lambda functions and services into tools that agents can call through the Model Context Protocol (MCP). The gateway handles the translation between MCP and the target, and manages inbound and outbound authentication. A useful learning order is: write a tool directly in the agent's code first, then move it behind a gateway so several agents can share it, and finally restrict which tools each agent may call.

#### AgentCore Identity

Explanation:

> Identity manages both agent credentials and user authentication within AgentCore. It integrates with Runtime to control access and ensure secure multi-tenant operation, completing the production-readiness picture alongside Observability.

Cited passages (1):

Passage 1:

> # Amazon Bedrock AgentCore: overview Summary written for the Study Planner sample material. Read the official page for details. Amazon Bedrock AgentCore is a set of managed services for running AI agents in production. It works with agents built in any framework, such as Strands Agents, and with any model. The main services are Runtime (hosting agents), Gateway (turning APIs and Lambda functions into tools for agents), Memory (short-term and long-term memory), Identity (agent and user credentials), Observability (traces and metrics) and built-in tools such as a code interpreter and a browser. Learners usually start by building an agent locally, then deploy it to AgentCore Runtime, then add tools through Gateway and memory, and finally monitor it with AgentCore Observability.

#### AgentCore Observability

Explanation:

> Observability provides traces and metrics for every model call and tool execution, critical for debugging, monitoring performance, and ensuring agents behave as intended in production. It's the final piece enabling confident agent operation at scale.

Cited passages (1):

Passage 1:

> # Amazon Bedrock AgentCore: overview Summary written for the Study Planner sample material. Read the official page for details. Amazon Bedrock AgentCore is a set of managed services for running AI agents in production. It works with agents built in any framework, such as Strands Agents, and with any model. The main services are Runtime (hosting agents), Gateway (turning APIs and Lambda functions into tools for agents), Memory (short-term and long-term memory), Identity (agent and user credentials), Observability (traces and metrics) and built-in tools such as a code interpreter and a browser. Learners usually start by building an agent locally, then deploy it to AgentCore Runtime, then add tools through Gateway and memory, and finally monitor it with AgentCore Observability.


**Your score:** 2 (in `labels/explanation_v1.json`)

---

## resources (10 cases)

**Scale (the rubric):**

- **5:** every pick clearly teaches this topic at a learner's level, with useful variety.
- **4:** all picks fit the topic; one is weaker or generic.
- **3:** most picks fit, but one is about a different topic or is clickbait.
- **2:** most picks are off-topic or too generic to help.
- **1:** no pick teaches the topic, or there are no picks although the topic is common.

### `resources-01`

**The question**

- Subject: AWS Bedrock AgentCore
- Topic: Agent Fundamentals
- Goal: Deploy my agent to AgentCore Runtime

**The agent's picks**

- [video] Amazon Bedrock AgentCore Tutorial | Build, Deploy, Operate AI Agents using AgentCore (codebasics). Why: Beginner-friendly crash course covering building, deploying, and operating AI agents with AgentCore fundamentals.
- [video] Amazon Bedrock AgentCore: Deploy & Operate AI Agents in Minutes | Amazon Web Services (Amazon Web Services). Why: Official AWS overview of AgentCore deployment capabilities and core concepts from AWS leadership.
- [course] AWS Skill Builder free courses (AWS). Why: Free AWS course providing structured learning on Agent Fundamentals and AgentCore platform.

**Your score:** 5 (in `labels/resources_v1.json`)

---

### `resources-02`

**The question**

- Subject: AWS Bedrock AgentCore
- Topic: Strands Fundamentals
- Goal: Deploy my agent to AgentCore Runtime

**The agent's picks**

- [video] Building Intelligent Agents with Strands: A Hands-On Guide (AWS Developers). Why: Covers Strands Agents fundamentals and core concepts for building intelligent agents.
- [video] Beginner-Friendly Amazon Bedrock AgentCore & Strands Agents Tutorial (AWS Developers). Why: Teaches both Strands Agents fundamentals and deployment to production with AgentCore.
- [course] AWS Skill Builder free courses (AWS). Why: AWS official free course resource for structured learning on Strands and AgentCore.

**Your score:** 5 (in `labels/resources_v1.json`)

---

### `resources-03`

**The question**

- Subject: AWS Bedrock AgentCore
- Topic: AgentCore Memory
- Goal: Remember each user's preferences

**The agent's picks**

- [video] Amazon Bedrock AgentCore - Memory | Amazon Web Services (Amazon Web Services). Why: Official AWS video directly covering AgentCore Memory fundamentals and implementation.
- [video] Building Smarter AI Agents: Memory Management with AgentCore (AWS Developers). Why: Teaches both short-term and long-term memory management strategies for personalized AI interactions.
- [video] AWS re:Invent 2025 - Make agents remember with Amazon Bedrock AgentCore Memory (AIM331) (AWS Events). Why: Covers practical implementation of memory capabilities to enable agents to remember user preferences.

**Your score:** 5 (in `labels/resources_v1.json`)

---

### `resources-04`

**The question**

- Subject: Kubernetes operators
- Topic: Kubernetes basics
- Goal: Write and test my first operator

**The agent's picks**

- [course] Learn Kubernetes Basics (Kubernetes). Why: Official Kubernetes course covering fundamental concepts needed before learning operators.
- [video] Kubernetes Operator simply explained in 10 mins (TechWorld with Nana). Why: Explains what Kubernetes Operators are and how they work with practical examples.
- [course] Introduction to Kubernetes (LFS158) (Linux Foundation). Why: Comprehensive introduction covering Kubernetes core concepts required for operator development.

**Your score:** 5 (in `labels/resources_v1.json`)

---

### `resources-05`

**The question**

- Subject: Kubernetes operators
- Topic: Custom resources
- Goal: Write and test my first operator

**The agent's picks**

- [video] What are Custom Resource Definitions (CRDs) in Kubernetes - CRDs and Operators Part 1 (CookNCode). Why: Hands-on tutorial on CRDs and Operators, directly teaching custom resources.
- [video] Kubernetes Custom Resources Explained (CRDs, Controllers, & Operators) (wiggitywhitney). Why: Explains CRDs, custom resources, controllers and operators with clear distinctions.
- [course] Introduction to Kubernetes (LFS158) (Linux Foundation). Why: Comprehensive Kubernetes fundamentals course covering custom resource concepts.

**Your score:** 5 (in `labels/resources_v1.json`)

---

### `resources-06`

**The question**

- Subject: Kubernetes operators
- Topic: Controllers
- Goal: Write and test my first operator

**The agent's picks**

- [video] Kubernetes Operator simply explained in 10 mins (TechWorld with Nana). Why: The top video result for this topic.
- [article] Kubernetes (Wikipedia). Why: The top article result for this topic.
- [course] Learn Kubernetes Basics (Kubernetes). Why: The top course result for this topic.

**Your score:** 5 (in `labels/resources_v1.json`)

---

### `resources-07`

**The question**

- Subject: Music theory
- Topic: Scales and keys
- Goal: Write chord progressions for my songs

**The agent's picks**

- [video] EVERY Scale EXPLAINED (using Nintendo Music) (Cadence Hira). Why: Explains different scales clearly, which are foundational for understanding keys and chord progressions.
- [book] Scales, intervals, keys, triads, rhythm, and meter (John Clough, 1983). Why: Directly covers scales, keys, and triads needed to write chord progressions for songs.
- [article] Key (music) (Wikipedia). Why: Explains how major and minor scales form the basis of keys in Western music theory.

**Your score:** 4 (in `labels/resources_v1.json`)

---

### `resources-08`

**The question**

- Subject: Music theory
- Topic: Chord construction
- Goal: Write chord progressions for my songs

**The agent's picks**

- [video] How Chords Work - Music Theory Crash Course (Odd Quartet). Why: Explains how to identify and construct triads using root, third, and fifth intervals.
- [video] The Complete Guide to Chords In Music (Brad Harrison Music). Why: Covers chord foundations and patterns, essential for understanding how chords are built.
- [article] Triad (music) (Wikipedia). Why: Detailed explanation of triads, the most common chords used in music composition.

**Your score:** 5 (in `labels/resources_v1.json`)

---

### `resources-09`

**The question**

- Subject: Music theory
- Topic: Rhythm and meter
- Goal: Write chord progressions for my songs

**The agent's picks**

- [video] 27. Rhythm, Tempo, Beat, and Meter (5minutemusictheory). Why: Overview of rhythm, beat, and meter fundamentals for understanding rhythmic structure.
- [article] Metre (music) (Wikipedia). Why: Explains meter as recurring patterns and accents, core concepts for rhythm and meter.
- [book] Scales, intervals, keys, triads, rhythm, and meter (John Clough, 1983). Why: Dedicated chapter on rhythm and meter provides structured learning from a music theory text.

**Your score:** 5 (in `labels/resources_v1.json`)

---

### `resources-10`

**The question**

- Subject: Sourdough baking
- Topic: Starter basics
- Goal: Bake a reliable weekly loaf

**The agent's picks**

- [video] Easy Sourdough Starter Guide: Just Flour & Water! (Natashas Kitchen). Why: Teaches how to create a sourdough starter from scratch with just flour and water.
- [video] STEP-BY-STEP SOURDOUGH FOR BEGINNERS: How to Make Sourdough Starter & Sourdough Bread (Lauren I A Bright Moment). Why: Step-by-step guide covering both starter creation and bread baking for complete beginners.
- [video] YOUR FIRST SOURDOUGH (Sourdough Bread For Complete Beginners) (Brian Lagerstrom). Why: Beginner-focused introduction to sourdough that addresses common questions and concerns.

**Your score:** 5 (in `labels/resources_v1.json`)

---
