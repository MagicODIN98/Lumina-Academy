const HISTORY_LIMIT = 100;

function historyKey() {
  const userId = localStorage.getItem("userId");
  return userId ? `lumina:exam-history:${userId}` : null;
}

function readHistory(key) {
  const stored = JSON.parse(localStorage.getItem(key) || "[]");

  return Array.isArray(stored)
    ? stored.filter(item =>
        item &&
        Number.isFinite(item.finishedAt) &&
        Math.abs(item.finishedAt) <= 8.64e15 &&
        Number.isInteger(item.total) &&
        item.total > 0 &&
        Number.isInteger(item.correct) &&
        item.correct >= 0 &&
        item.correct <= item.total &&
        typeof item.university === "string"
      )
    : [];
}

export function loadExamHistory() {
  try {
    const key = historyKey();
    return key ? readHistory(key) : [];
  } catch {
    return [];
  }
}

export function saveExamResult(result) {
  try {
    const key = historyKey();
    if (!key) return false;

    let history;
    try {
      history = readHistory(key);
    } catch (error) {
      if (!(error instanceof SyntaxError)) throw error;
      history = [];
    }

    const updated = [result, ...history].slice(0, HISTORY_LIMIT);
    localStorage.setItem(key, JSON.stringify(updated));
    return true;
  } catch {
    return false;
  }
}