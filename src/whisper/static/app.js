"use strict";

// The routes answer 400/404/422 with real HTML; make htmx swap those fragments instead of
// discarding them, or the user sees a dead button.
htmx.config.responseHandling = [
  {code: "204", swap: false},
  {code: "[23]..", swap: true},
  {code: "422", swap: true, error: false},
  {code: "[45]..", swap: true, error: true},
];

const dialog = document.getElementById("dialog");
const dialogBody = document.getElementById("dialogBody");
const toast = document.getElementById("messageToast");
const toastTitle = document.getElementById("toastTitle");
const toastMessage = document.getElementById("toastMessage");
const toastProgressBar = document.getElementById("toastProgressBar");

// The toast, 6 s with a progress bar, paused while the pointer or focus is on it.
let toastTimer = null;
let toastCountdown = null;
let toastRemaining = 0;

function showToast(message, kind = "success") {
  if (kind === true || kind === "true" || kind === "True") kind = "success";
  if (kind === false || kind === "false" || kind === "False") kind = "error";
  toast.classList.remove("warning", "error");
  if (kind !== "success") toast.classList.add(kind);
  toastTitle.textContent = kind === "warning" ? "Warning" : kind === "error" ? "Error" : "Success";
  toastMessage.textContent = message;
  // Shown again, so it is the newest in the top layer: above a dialog opened since.
  if (toast.matches(":popover-open")) toast.hidePopover();
  // An open modal dialog makes everything outside it inert, the toast's close button too.
  (dialog.open ? dialog : document.body).append(toast);
  toast.showPopover();
  clearTimeout(toastTimer);
  clearInterval(toastCountdown);
  toastRemaining = 6000;
  toastProgressBar.style.width = "100%";
  toastCountdown = setInterval(() => {
    toastRemaining -= 10;
    toastProgressBar.style.width = `${Math.max(0, toastRemaining / 6000 * 100)}%`;
    if (toastRemaining <= 0) hideToast();
  }, 10);
  toastTimer = setTimeout(hideToast, 6000);
}

function hideToast() {
  clearTimeout(toastTimer);
  clearInterval(toastCountdown);
  if (toast.matches(":popover-open")) toast.hidePopover();
}

function pauseToast() {
  clearTimeout(toastTimer);
  clearInterval(toastCountdown);
}

function resumeToast() {
  if (!toast.matches(":popover-open") || toastRemaining <= 0) return;
  clearInterval(toastCountdown);
  toastCountdown = setInterval(() => {
    toastRemaining -= 10;
    toastProgressBar.style.width = `${Math.max(0, toastRemaining / 6000 * 100)}%`;
    if (toastRemaining <= 0) hideToast();
  }, 10);
  toastTimer = setTimeout(hideToast, toastRemaining);
}

toast.addEventListener("mouseenter", pauseToast);
toast.addEventListener("focusin", pauseToast);
toast.addEventListener("mouseleave", resumeToast);
toast.addEventListener("focusout", (event) => {
  if (!toast.contains(event.relatedTarget)) resumeToast();
});

// The server sends HX-Trigger: {"toast": {"message": ..., "kind": "success" | "warning" | "error"}}.
document.body.addEventListener("toast", (event) => showToast(event.detail.message, event.detail.kind));

// A dialog's content arrives by htmx into #dialogBody; open it once it is there.
document.body.addEventListener("htmx:afterSwap", (event) => {
  const target = event.detail.target;
  if ((target === dialog || target === dialogBody) && dialogBody.innerHTML.trim() && !dialog.open) {
    dialog.showModal();
    dialog.focus(); // the dialog itself, not its close button (no focus ring on open)
  }
});

// After a save the server sends HX-Trigger-After-Swap: {"closeDialog": true} with the refreshed page.
document.body.addEventListener("closeDialog", () => {
  dialogBody.innerHTML = "";
  if (dialog.open) dialog.close();
});

// A closed dialog is emptied, so the next one starts clean and a stale form cannot be saved.
// A toast shown inside it moves out, and stays for the rest of its time.
dialog.addEventListener("close", () => {
  dialogBody.innerHTML = "";
  if (dialog.contains(toast)) {
    const open = toast.matches(":popover-open");
    document.body.append(toast);
    if (open) toast.showPopover();
  }
});

// hx-confirm asks in the page's own dialog, not the browser's box. The element may carry
// data-confirm-detail (a sentence under the question) and data-confirm-button (its label).
const confirmDialog = document.getElementById("confirmDialog");
let confirmedRequest = null;

document.body.addEventListener("htmx:confirm", (event) => {
  if (!event.detail.question) return;
  event.preventDefault();
  const source = event.detail.elt.closest("[hx-confirm]") || event.detail.elt;
  document.getElementById("confirmTitle").textContent = event.detail.question;
  document.getElementById("confirmDetail").textContent = source.dataset.confirmDetail || "";
  document.getElementById("confirmButton").textContent = source.dataset.confirmButton || "Confirm";
  confirmedRequest = event.detail.issueRequest;
  confirmDialog.returnValue = "";
  confirmDialog.showModal();
});

// Escape and the close button leave returnValue empty or "cancel": nothing is sent.
confirmDialog.addEventListener("close", () => {
  const issue = confirmedRequest;
  confirmedRequest = null;
  if (confirmDialog.returnValue === "confirm" && issue) issue(true);
});

// Copy buttons. navigator.clipboard needs HTTPS or localhost; on the LAN over http the old
// way still works, with a field next to the button: an open modal dialog makes the rest of
// the page inert.
function fallbackCopy(text, near) {
  return new Promise((resolve, reject) => {
    const focused = document.activeElement;
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    near.after(area);
    area.select();
    let ok = false;
    try {
      ok = document.execCommand("copy");
    } catch (error) {
      ok = false;
    }
    area.remove();
    focused.focus();
    if (ok) resolve();
    else reject(new Error("copy refused"));
  });
}

function copyText(text, near) {
  if (navigator.clipboard && window.isSecureContext) {
    return navigator.clipboard.writeText(text).catch(() => fallbackCopy(text, near));
  }
  return fallbackCopy(text, near);
}

document.addEventListener("click", (event) => {
  const copy = event.target.closest("[data-copy]");
  if (copy) {
    copyText(copy.dataset.copy, copy).then(
      () => showToast(copy.dataset.copied || "Copied.", "success"),
      () => showToast("Could not copy: select the text and copy it by hand.", "error"));
  }
  // A card's text opens the note, as its title does; not a click on a link or the end of a
  // drag that selected text.
  const text = event.target.closest(".note-body");
  if (text && !event.target.closest("a") && getSelection().isCollapsed) {
    text.closest(".note-card").querySelector(".note-open").click();
  }
  const close = event.target.closest("[data-close-dialog]");
  if (close) close.closest("dialog").close();
  if (event.target.closest("[data-close-toast]")) hideToast();
  const dismiss = event.target.closest("[data-dismiss-alert]");
  if (dismiss) dismiss.closest('[role="alert"]').remove();
});
