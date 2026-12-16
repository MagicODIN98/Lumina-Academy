// Historial de exámenes por usuario (almacenamiento local del navegador).
const HISTORY_LIMIT = 100;

function historyKey() {
  const userId = localStorage.getItem("userId");
  return userId ? `lumina:exam-history:${userId}` : null;
}

function isValidHistoryItem(item) {
  return Boolean(
    item &&
    Number.isFinite(item.finishedAt) &&
    Math.abs(item.finishedAt) <= 8.64e15 &&
    Number.isInteger(item.total) &&
    item.total > 0 &&
    Number.isInteger(item.correct) &&
    item.correct >= 0 &&
    item.correct <= item.total &&
    typeof item.university === "string"
  );
}

function readHistory(key) {
  const stored = JSON.parse(localStorage.getItem(key) || "[]");
  return Array.isArray(stored) ? stored.filter(isValidHistoryItem) : [];
}

/** Recupera el historial del usuario actual. Conserva compatibilidad con registros antiguos. */
export function loadExamHistory() {
  try {
    const key = historyKey();
    return key ? readHistory(key) : [];
  } catch {
    return [];
  }
}

/** Guarda un resultado nuevo sin eliminar el historial anterior del usuario. */
export function saveExamResult(result) {
  try {
    const key = historyKey();
    if (!key || !result || typeof result !== "object") return false;

    let history;
    try {
      history = readHistory(key);
    } catch (error) {
      if (!(error instanceof SyntaxError)) throw error;
      history = [];
    }

    const correct = Number(result.correct);
    const total = Number(result.total);
    const finishedAt = Number(result.finishedAt);

    if (
      !Number.isFinite(finishedAt) ||
      !Number.isInteger(total) || total <= 0 ||
      !Number.isInteger(correct) || correct < 0 || correct > total ||
      typeof result.university !== "string"
    ) {
      return false;
    }

    const incorrect = Number.isInteger(result.incorrect)
      ? Math.max(0, Math.min(total - correct, result.incorrect))
      : Math.max(0, total - correct - (Number.isInteger(result.unanswered) ? result.unanswered : 0));

    const unanswered = Number.isInteger(result.unanswered)
      ? Math.max(0, Math.min(total - correct - incorrect, result.unanswered))
      : Math.max(0, total - correct - incorrect);

    const normalized = {
      ...result,
      finishedAt,
      university: result.university,
      mode: result.mode === "simulacro" ? "simulacro" : "practica",
      correct,
      incorrect,
      unanswered,
      total,
      percentage: Number.isFinite(result.percentage)
        ? Math.round(Math.max(0, Math.min(100, result.percentage)))
        : Math.round((correct / total) * 100),
      durationSeconds: Number.isFinite(result.durationSeconds)
        ? Math.max(0, Math.floor(result.durationSeconds))
        : 0,
      topics: Array.isArray(result.topics) ? result.topics : []
    };

    const updated = [normalized, ...history].slice(0, HISTORY_LIMIT);
    localStorage.setItem(key, JSON.stringify(updated));
    return true;
  } catch (error) {
    console.error("No se pudo guardar el historial del examen:", error);
    return false;
  }
}