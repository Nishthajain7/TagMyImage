const state = {
  image: null,
  selected: [],
  results: [],
  activeIndex: -1,
  demoMode: true,
  loading: false,
};

const $ = (selector) => document.querySelector(selector);
const photo = $("#photo");
const placeholder = $("#photo-placeholder");
const searchInput = $("#tag-search");
const resultsList = $("#search-results");
const saveButton = $("#save-button");
const notice = $("#notice");
let searchTimer;
let categorySearchTimer;
let categoryResults = [];
let categoryActiveIndex = -1;

async function api(url, options = {}) {
  const headers = { "X-Requested-With": "fetch", ...(options.headers || {}) };
  if (options.body) headers["Content-Type"] = "application/json";
  const response = await fetch(url, { ...options, headers });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.error || "Something went wrong. Please try again.");
  return payload;
}

function showNotice(message, type = "") {
  notice.textContent = message;
  notice.className = `notice ${type}`.trim();
}

function setLoading(loading) {
  state.loading = loading;
  $("#loading").hidden = !loading;
  $("#start-button").disabled = loading;
  $("#skip-button").disabled = loading;
  $("#change-category").disabled = loading;
  saveButton.disabled = loading || !state.image || state.selected.length === 0;
}

async function loadImage() {
  if (state.loading) return;
  setLoading(true);
  showNotice("");
  try {
    const category = $("#category").value.trim();
    const image = await api(`/api/image?category=${encodeURIComponent(category)}`);
    state.image = image;
    state.selected = [];
    photo.src = image.image_url;
    photo.alt = image.title.replace(/^File:/, "");
    photo.hidden = false;
    placeholder.hidden = true;
    $("#image-title").textContent = image.title.replace(/^File:/, "");
    $("#image-description").textContent = image.description || "No description provided.";
    const chips = $("#image-categories");
    chips.replaceChildren();
    image.categories.slice(0, 8).forEach((categoryName) => {
      const chip = document.createElement("span");
      chip.className = "chip";
      chip.textContent = categoryName;
      chips.append(chip);
    });
    const link = $("#commons-link");
    link.href = image.source_url;
    link.hidden = false;
    renderSelected();
    searchInput.focus();
  } catch (error) {
    showNotice(error.message, "error");
  } finally {
    setLoading(false);
  }
}

async function searchItems(query) {
  if (!query.trim()) {
    closeResults();
    return;
  }
  try {
    const data = await api(`/api/search?q=${encodeURIComponent(query)}&language=${encodeURIComponent($("#language").value)}`);
    if (searchInput.value.trim() !== query.trim()) return;
    const alreadyDepicted = new Set(state.image?.existing_depicts || []);
    state.results = data.items
      .filter((item) => !state.selected.some((selected) => selected.id === item.id))
      .map((item) => ({
        ...item,
        alreadyExists: alreadyDepicted.has(item.id),
      }));
    state.activeIndex = state.results.length ? 0 : -1;
    renderResults();
  } catch (error) {
    state.results = [];
    renderResults();
    showNotice(error.message, "error");
  }
}

function renderResults() {
  resultsList.replaceChildren();
  if (
    state.activeIndex >= state.results.length ||
    (state.activeIndex >= 0 && state.results[state.activeIndex]?.alreadyExists)
  ) {
    const firstEnabled = state.results.findIndex((item) => !item.alreadyExists);
    state.activeIndex = firstEnabled;
  }
  state.results.forEach((item, index) => {
    const option = document.createElement("li");
    option.id = `result-${index}`;
    option.setAttribute("role", "option");
    option.setAttribute("aria-selected", String(index === state.activeIndex));
    option.setAttribute("aria-disabled", String(item.alreadyExists));
    option.className = [
      "search-result",
      index === state.activeIndex ? "active" : "",
      item.alreadyExists ? "disabled" : "",
    ].filter(Boolean).join(" ");
    const primary = document.createElement("span");
    primary.className = "result-label";
    primary.textContent = item.label;
    const secondary = document.createElement("span");
    secondary.className = "result-description";
    secondary.textContent = `${item.id}${item.description ? ` · ${item.description}` : ""}${item.alreadyExists ? " · already exists" : ""}`;
    if (item.alreadyExists) {
      option.setAttribute("aria-label", `${item.label}, ${item.id}, already depicts this image`);
    }
    option.append(primary, secondary);
    option.addEventListener("mousedown", (event) => {
      event.preventDefault();
      if (!item.alreadyExists) addTag(item);
    });
    resultsList.append(option);
  });
  if (!state.results.length) {
    const empty = document.createElement("li");
    empty.className = "search-result no-results";
    empty.textContent = "No matching concepts. Try another word.";
    resultsList.append(empty);
  }
  resultsList.hidden = false;
  searchInput.setAttribute("aria-expanded", "true");
  searchInput.setAttribute("aria-activedescendant", state.activeIndex >= 0 ? `result-${state.activeIndex}` : "");
}

function closeResults() {
  resultsList.hidden = true;
  searchInput.setAttribute("aria-expanded", "false");
  searchInput.removeAttribute("aria-activedescendant");
  state.activeIndex = -1;
}

function addTag(item) {
  if (
    state.selected.length >= 5 ||
    state.selected.some((selected) => selected.id === item.id) ||
    (state.image?.existing_depicts || []).includes(item.id)
  ) return;
  state.selected.push(item);
  searchInput.value = "";
  state.results = [];
  closeResults();
  showNotice("");
  renderSelected();
  searchInput.focus();
}

function removeTag(id) {
  state.selected = state.selected.filter((item) => item.id !== id);
  renderSelected();
}

function renderSelected() {
  const area = $("#selected-tags");
  area.replaceChildren();
  const alreadyAdded = state.image?.existing_depicts || [];
  alreadyAdded.forEach((id) => {
    const tag = document.createElement("span");
    tag.className = "tag existing-tag";
    tag.textContent = `${id} · already depicts`;
    area.append(tag);
  });
  state.selected.forEach((item) => {
    const tag = document.createElement("span");
    tag.className = "tag";
    const label = document.createElement("span");
    label.textContent = `${item.label} · ${item.id}`;
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "remove-tag";
    remove.textContent = "×";
    remove.setAttribute("aria-label", `Remove ${item.label}`);
    remove.addEventListener("click", () => removeTag(item.id));
    tag.append(label, remove);
    area.append(tag);
  });
  if (!state.selected.length && !alreadyAdded.length) {
    const empty = document.createElement("p");
    empty.className = "empty-tags";
    empty.textContent = "Your selected concepts will appear here.";
    area.append(empty);
  }
  $("#tag-count").textContent = `${state.selected.length}/5`;
  $("#selected-hint").textContent = state.selected.length ? `· ${state.selected.length} selected` : "· choose at least one";
  saveButton.disabled = state.loading || !state.image || state.selected.length === 0;
}

async function saveAndNext() {
  if (saveButton.disabled || state.loading) return;
  setLoading(true);
  saveButton.textContent = "Saving…";
  try {
    const result = await api("/api/save", {
      method: "POST",
      body: JSON.stringify({ item_ids: state.selected.map((item) => item.id) }),
    });
    $("#score").textContent = result.score;
    $("#streak").textContent = result.streak;
    $("#multiplier").textContent = `×${result.multiplier}`;
    const savedMessage = `${result.added.length} ${result.demo_mode ? "demo tag(s) recorded" : "tag(s) saved to Commons"} · +${result.points} points`;
    await refreshLeaderboard();
    state.loading = false;
    await loadImage();
    showNotice(savedMessage, "success");
  } catch (error) {
    showNotice(error.message, "error");
  } finally {
    setLoading(false);
    saveButton.innerHTML = 'Save &amp; Next <span aria-hidden="true">→</span>';
    renderSelected();
  }
}

async function skipImage() {
  if (state.loading) return;
  try {
    const result = await api("/api/skip", { method: "POST", body: "{}" });
    $("#streak").textContent = "0";
    $("#multiplier").textContent = "×1";
    state.selected = [];
    await loadImage();
    showNotice("Photo skipped. Your streak starts fresh.", "info");
  } catch (error) {
    showNotice(error.message, "error");
  }
}

async function updateMode() {
  const checkbox = $("#demo-mode");
  const desired = checkbox.checked;
  try {
    const result = await api("/api/mode", { method: "POST", body: JSON.stringify({ demo_mode: desired }) });
    state.demoMode = result.demo_mode;
    $("#mode-label").textContent = result.demo_mode ? "Demo mode" : "Live mode";
    showNotice(desired ? "Demo mode is on. No Commons edits will be made." : "Live mode is on. Saves make real Commons edits.", "info");
  } catch (error) {
    checkbox.checked = true;
    state.demoMode = true;
    showNotice(error.message, "error");
  }
}

async function refreshLeaderboard() {
  try {
    const data = await api("/api/leaderboard");
    const list = $("#leaderboard-list");
    list.replaceChildren();
    if (!data.entries.length) {
      const empty = document.createElement("li");
      empty.className = "leader-empty";
      empty.textContent = "Be the first to add a tag today.";
      list.append(empty);
      return;
    }
    data.entries.forEach((entry, index) => {
      const row = document.createElement("li");
      row.className = "leader-row";
      const rank = document.createElement("span");
      rank.className = "rank";
      rank.textContent = String(index + 1).padStart(2, "0");
      const name = document.createElement("span");
      name.className = "leader-name";
      name.textContent = entry.player_name;
      const points = document.createElement("strong");
      points.textContent = `${entry.points} pts`;
      row.append(rank, name, points);
      list.append(row);
    });
  } catch {
    $("#leaderboard-list").replaceChildren();
    const empty = document.createElement("li");
    empty.className = "leader-empty";
    empty.textContent = "Leaderboard unavailable right now.";
    $("#leaderboard-list").append(empty);
  }
}

async function loadSession() {
  try {
    const data = await api("/api/session");
    $("#score").textContent = data.score;
    $("#streak").textContent = data.streak;
    $("#multiplier").textContent = `×${data.multiplier}`;
    state.demoMode = data.demo_mode;
    $("#demo-mode").checked = data.demo_mode;
    $("#mode-label").textContent = data.demo_mode ? "Demo mode" : "Live mode";
  } catch {
    showNotice("Could not load your game session.", "error");
  }
}

async function searchCategories(query) {
  if (!query.trim()) {
    closeCategoryResults();
    return;
  }
  try {
    const data = await api(
      `/api/categories?q=${encodeURIComponent(query)}`
    );
    if ($("#category").value.trim() !== query.trim()) return;
    categoryResults = data.categories;
    categoryActiveIndex = categoryResults.length ? 0 : -1;
    renderCategoryResults();
  } catch (error) {
    closeCategoryResults();
    showNotice(error.message, "error");
  }
}

function renderCategoryResults() {
  const list = $("#category-results");
  list.replaceChildren();
  if (!categoryResults.length) {
    closeCategoryResults();
    return;
  }
  categoryResults.forEach((category, index) => {
    const option = document.createElement("li");
    option.id = `category-result-${index}`;
    option.setAttribute("role", "option");
    option.setAttribute("aria-selected", String(index === categoryActiveIndex));
    option.className = `category-result${index === categoryActiveIndex ? " active" : ""}`;

    const label = document.createElement("strong");
    label.textContent = category.label;
    const title = document.createElement("span");
    title.textContent = category.title;
    option.append(label, title);
    option.addEventListener("mousedown", (event) => {
      event.preventDefault();
      selectCategory(category);
    });
    list.append(option);
  });
  list.hidden = false;
  $("#category").setAttribute("aria-controls", "category-results");
  $("#category").setAttribute("aria-expanded", "true");
  $("#category").setAttribute(
    "aria-activedescendant",
    categoryActiveIndex >= 0 ? `category-result-${categoryActiveIndex}` : ""
  );
}

function closeCategoryResults() {
  const list = $("#category-results");
  list.hidden = true;
  $("#category").setAttribute("aria-expanded", "false");
  $("#category").removeAttribute("aria-activedescendant");
  categoryActiveIndex = -1;
}

function selectCategory(category) {
  $("#category").value = category.title;
  closeCategoryResults();
  $("#category").focus();
}

searchInput.addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => searchItems(searchInput.value), 220);
});

searchInput.addEventListener("keydown", (event) => {
  if (event.key === "ArrowDown" && !resultsList.hidden) {
    event.preventDefault();
    let nextIndex = Math.min(state.activeIndex + 1, state.results.length - 1);
    while (nextIndex < state.results.length - 1 && state.results[nextIndex]?.alreadyExists) {
      nextIndex += 1;
    }
    state.activeIndex = nextIndex;
    renderResults();
    searchInput.setAttribute("aria-activedescendant", `result-${state.activeIndex}`);
  } else if (event.key === "ArrowUp" && !resultsList.hidden) {
    event.preventDefault();
    let previousIndex = Math.max(state.activeIndex - 1, 0);
    while (previousIndex > 0 && state.results[previousIndex]?.alreadyExists) {
      previousIndex -= 1;
    }
    state.activeIndex = previousIndex;
    renderResults();
    searchInput.setAttribute("aria-activedescendant", `result-${state.activeIndex}`);
  } else if (event.key === "Enter") {
    event.preventDefault();
    if (!resultsList.hidden && state.activeIndex >= 0 && state.results[state.activeIndex]) {
      addTag(state.results[state.activeIndex]);
    } else if (state.selected.length) {
      saveAndNext();
    }
  }
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Tab" && document.activeElement === document.body && state.image) {
    event.preventDefault();
    skipImage();
  }
  if (event.key === "Escape" && state.image) {
    if (resultsList.hidden) skipImage();
    else closeResults();
  }
});

document.addEventListener("click", (event) => {
  if (!event.target.closest(".search-wrap")) closeResults();
  if (!event.target.closest(".category-field")) closeCategoryResults();
});

$("#start-button").addEventListener("click", loadImage);
$("#change-category").addEventListener("click", loadImage);
$("#save-button").addEventListener("click", saveAndNext);
$("#skip-button").addEventListener("click", skipImage);
$("#demo-mode").addEventListener("change", updateMode);
$("#language").addEventListener("change", () => {
  if (searchInput.value.trim()) searchItems(searchInput.value);
});

const categoryInput = $("#category");
categoryInput.setAttribute("aria-expanded", "false");
categoryInput.setAttribute("aria-autocomplete", "list");

categoryInput.addEventListener("input", () => {
  clearTimeout(categorySearchTimer);
  categorySearchTimer = setTimeout(
    () => searchCategories(categoryInput.value),
    220
  );
});

categoryInput.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    closeCategoryResults();
  } else if (event.key === "ArrowDown" && categoryResults.length) {
    event.preventDefault();
    categoryActiveIndex = Math.min(
      categoryActiveIndex + 1,
      categoryResults.length - 1
    );
    renderCategoryResults();
  } else if (event.key === "ArrowUp" && categoryResults.length) {
    event.preventDefault();
    categoryActiveIndex = Math.max(categoryActiveIndex - 1, 0);
    renderCategoryResults();
  } else if (
    event.key === "Enter" &&
    categoryActiveIndex >= 0 &&
    categoryResults[categoryActiveIndex]
  ) {
    event.preventDefault();
    selectCategory(categoryResults[categoryActiveIndex]);
  }
});

loadSession();
refreshLeaderboard();
