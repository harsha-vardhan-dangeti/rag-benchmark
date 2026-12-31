/** Every term the app uses that a newcomer might not know, in plain words. Shown in tooltips and the help panel. */
export type TermKey = keyof typeof GLOSSARY

export const GLOSSARY = {
  rag: {
    term: 'RAG bot',
    text: 'A chatbot that answers from your own documents. It first searches them for relevant passages, then writes an answer from what it found.',
  },
  document_set: {
    term: 'Document set',
    text: 'The files your bot answers from, uploaded together. You can add more than one set to a project.',
  },
  indexing: {
    term: 'Indexing',
    text: 'Preparing documents for search: splitting them into passages and turning each passage into numbers a computer can compare. It runs by itself after you upload.',
  },
  chunk_size: {
    term: 'Chunk size',
    text: 'How long each passage is, in tokens (a token is about ¾ of a word). Small chunks are precise; big chunks keep more context around each fact.',
  },
  overlap: {
    term: 'Overlap',
    text: 'How many tokens neighbouring passages share, so a sentence cut at a boundary still appears whole in one of them.',
  },
  embedding: {
    term: 'Embedding model',
    text: 'Turns text into a list of numbers that captures its meaning, so passages about the same idea end up close together even when the words differ.',
  },
  vector: {
    term: 'Vector search',
    text: 'Finds passages with a similar meaning to the question, even if they use different words.',
  },
  keyword: {
    term: 'Keyword search',
    text: 'Finds passages that contain the exact words in the question. Good for names, codes and error messages.',
  },
  hybrid: {
    term: 'Hybrid search',
    text: 'Runs keyword and vector search together and merges the two result lists, so it catches both exact terms and paraphrases.',
  },
  reranker: {
    term: 'Reranker',
    text: 'A second, more careful model that re-reads the top search results and puts the most useful ones first. Slower, usually more accurate.',
  },
  top_k: {
    term: 'Passages kept',
    text: 'How many passages the bot reads before it answers. More gives it more to go on, but costs more and can add noise.',
  },
  answer_model: {
    term: 'Answer model',
    text: 'The model that writes the final answer from the passages. "Extractive" needs no AI: it picks the best sentence from the passages as-is.',
  },
  setup: {
    term: 'Setup',
    text: 'One way of building your bot: how documents are split, how passages are found, and which model writes the answer. You compare setups to pick the best.',
  },
  test_set: {
    term: 'Test set',
    text: 'A fixed list of questions with known correct answers, like an exam. Every setup answers the same questions so their scores are fair to compare.',
  },
  evidence: {
    term: 'Evidence',
    text: 'The exact sentence in your documents that answers a question. It lets us check whether search found the right place.',
  },
  review: {
    term: 'Review',
    text: 'An AI drafts the questions, but it can be wrong. You check each one against its source: approve it, fix it, or delete it.',
  },
  frozen: {
    term: 'Frozen',
    text: 'Locked. A frozen test set can never change, so scores from different days stay comparable. To change it, make a new version.',
  },
  run: {
    term: 'Run',
    text: 'One exam session: every chosen setup answers every question, the answers are graded, and the setups are ranked.',
  },
  quality: {
    term: 'Quality score',
    text: 'One number from 0 to 1 that sums up how well a setup did: the average of the grading metrics. Higher is better.',
  },
  context_recall: {
    term: 'Context recall',
    text: 'Did search find the passages needed to answer? 1.0 means everything needed was found.',
  },
  context_precision: {
    term: 'Context precision',
    text: 'Were the useful passages ranked near the top, rather than buried among irrelevant ones?',
  },
  faithfulness: {
    term: 'Faithfulness',
    text: "Did the answer stick to what the passages say, without making things up? Low faithfulness means the bot invents facts.",
  },
  answer_relevancy: {
    term: 'Answer relevancy',
    text: 'Did the answer actually address the question that was asked?',
  },
  hit_rate: {
    term: 'Hit rate',
    text: 'How often the passage containing the evidence appeared anywhere in the results. 0.9 means it was found for 9 questions in 10.',
  },
  mrr: {
    term: 'MRR',
    text: 'How near the top the right passage was. 1.0 means always first; 0.5 means usually second.',
  },
  answer_f1: {
    term: 'Answer F1',
    text: "How many words the bot's answer shares with the reference answer. A rough check used when no AI grader is available.",
  },
  pass_mark: {
    term: 'Pass mark',
    text: 'A question passes when its quality is 0.5 or higher and it had no error. A small change in score only counts when it crosses this line.',
  },
  evidence_rank: {
    term: 'Evidence rank',
    text: "Where the passage containing the evidence quote came in the setup's search results. \"Not in top 5\" means search didn't return it at all.",
  },
  latency: {
    term: 'p50 and p95 latency',
    text: 'How long an answer takes. p50 is the typical time; p95 is the slow case: 95 answers in 100 are faster than this.',
  },
  cost: {
    term: 'Cost per question',
    text: "What one answer costs in model fees: searching plus writing the answer. Grading isn't included because your users never pay for it.",
  },
  baseline: {
    term: 'Baseline',
    text: 'A run you trust, kept as the reference point. Future runs are compared with it to catch scores going down.',
  },
  ci_gate: {
    term: 'CI gate',
    text: 'An automatic check on every pull request in GitHub: it runs a short exam and blocks the merge if quality drops.',
  },
  floor: {
    term: 'Floor',
    text: 'The lowest score a metric may have. Any run below it fails the gate, whatever the baseline says.',
  },
  max_drop: {
    term: 'Allowed drop',
    text: 'How far a metric may fall below the baseline before the gate fails. 0.05 means a fall from 0.80 to 0.74 fails.',
  },
  ci_subset: {
    term: 'Questions per CI run',
    text: 'CI runs answer only this many questions, chosen in advance, so checks stay fast and cheap.',
  },
  token_budget: {
    term: 'Token budget',
    text: 'A spending cap for one run, counted in tokens. The run stops early if it is used up, so a mistake can never run up a big bill.',
  },
  offline: {
    term: 'Offline mode',
    text: "No OpenAI key is set, so everything runs on this computer for free: a local embedding model, extractive answers, and search-only scores. Add a key in Settings to grade full answers.",
  },
} as const

/** The four stages, in the order a newcomer goes through them. Used by the welcome page and the help panel. */
export const JOURNEY = [
  {
    title: 'Add your documents',
    text: 'Upload the files your bot answers from. We split and index them for search automatically.',
  },
  {
    title: 'Check the exam questions',
    text: 'An AI drafts questions from your documents, each with the sentence that answers it. You approve the good ones.',
  },
  {
    title: 'Run the comparison',
    text: 'Four ready-made setups answer every question. Each answer is graded, timed and priced.',
  },
  {
    title: 'Ship the winner',
    text: 'The scoreboard tells you which setup to use and why. Then a GitHub check keeps it from getting worse.',
  },
] as const
