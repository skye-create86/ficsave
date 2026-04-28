// ── FicSave Google Apps Script ────────────────────────────────────────────
// Paste this entire file into Extensions → Apps Script in your spreadsheet.
// Then reload the sheet — a "FicSave" menu will appear at the top.
// First time only: click FicSave → Setup Checkboxes.

var FICSAVE_TAB = 'FicSave List';
var FICS_TAB    = 'Fics';
var AO3_COL     = 1;   // Column A — AO3 URL
var SELECT_COL  = 44;  // Column AR — checkbox for "Move to Fics"


// ── Receive pushes from FicSave app ───────────────────────────────────────

function doPost(e) {
  try {
    var data = JSON.parse(e.postData.contents);
    var ss    = SpreadsheetApp.getActiveSpreadsheet();
    var sheet = ss.getSheetByName(data.tab || FICSAVE_TAB);

    if (!sheet) {
      return jsonResponse({ ok: false, error: 'Tab not found: ' + data.tab });
    }

    // Write headers only if the sheet is completely empty
    if (sheet.getLastRow() === 0 && data.headers && data.headers.length > 0) {
      sheet.appendRow(data.headers);
    }

    if (!data.rows || data.rows.length === 0) {
      return jsonResponse({ ok: true, count: 0 });
    }

    // Deduplicate — skip any row whose AO3 URL already exists in this tab
    var existing = getExistingUrls(sheet);
    var added = 0;

    data.rows.forEach(function (row) {
      var ao3Url = (row[0] || '').toString().trim();
      if (ao3Url && existing.has(ao3Url.toLowerCase())) return;
      sheet.appendRow(row);
      if (ao3Url) existing.add(ao3Url.toLowerCase());
      added++;
    });

    // Add checkboxes to any new rows
    refreshCheckboxes_();

    return jsonResponse({ ok: true, count: added });

  } catch (err) {
    return jsonResponse({ ok: false, error: err.message });
  }
}


// ── Remove duplicate rows in FicSave List ─────────────────────────────────

function removeDuplicates() {
  var sheet = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(FICSAVE_TAB);
  if (!sheet) { showAlert('Tab "' + FICSAVE_TAB + '" not found.'); return; }

  var lastRow = sheet.getLastRow();
  if (lastRow < 2) { showAlert('Nothing to deduplicate.'); return; }

  var data        = sheet.getDataRange().getValues();
  var seen        = {};
  var rowsToDelete = [];

  for (var i = 1; i < data.length; i++) {          // skip header row (index 0)
    var url = (data[i][AO3_COL - 1] || '').toString().trim().toLowerCase();
    if (!url) continue;
    if (seen[url]) {
      rowsToDelete.push(i + 1);                     // 1-indexed sheet row
    } else {
      seen[url] = true;
    }
  }

  // Delete from bottom up so row numbers stay valid
  for (var j = rowsToDelete.length - 1; j >= 0; j--) {
    sheet.deleteRow(rowsToDelete[j]);
  }

  showAlert('Done! Removed ' + rowsToDelete.length + ' duplicate(s).');
}


// ── Move checked rows to Fics tab ─────────────────────────────────────────

function moveSelectedToFics() {
  var ss   = SpreadsheetApp.getActiveSpreadsheet();
  var src  = ss.getSheetByName(FICSAVE_TAB);
  var dest = ss.getSheetByName(FICS_TAB);

  if (!src)  { showAlert('Tab "' + FICSAVE_TAB + '" not found.'); return; }
  if (!dest) { showAlert('Tab "' + FICS_TAB + '" not found.'); return; }

  var lastRow = src.getLastRow();
  if (lastRow < 2) { showAlert('No rows to move.'); return; }

  var allData      = src.getDataRange().getValues();
  var rowsToMove   = [];
  var rowsToDelete = [];

  for (var i = 1; i < allData.length; i++) {        // skip header
    if (allData[i][SELECT_COL - 1] === true) {
      rowsToMove.push(allData[i].slice(0, SELECT_COL - 1)); // data only, no checkbox
      rowsToDelete.push(i + 1);
    }
  }

  if (rowsToMove.length === 0) {
    showAlert('No rows selected. Check the boxes in the "Move to Fics?" column first.');
    return;
  }

  // Skip anything already in Fics (by AO3 URL)
  var destUrls = getExistingUrls(dest);
  var moved    = 0;
  var skipped  = 0;

  rowsToMove.forEach(function (row) {
    var url = (row[AO3_COL - 1] || '').toString().trim().toLowerCase();
    if (url && destUrls.has(url)) { skipped++; return; }
    dest.appendRow(row);
    if (url) destUrls.add(url);
    moved++;
  });

  // Delete moved rows from FicSave List (bottom up)
  for (var j = rowsToDelete.length - 1; j >= 0; j--) {
    src.deleteRow(rowsToDelete[j]);
  }

  var msg = 'Moved ' + moved + ' fic(s) to the Fics tab.';
  if (skipped > 0) msg += '\n(' + skipped + ' skipped — already in Fics.)';
  showAlert(msg);
}


// ── Setup: add checkbox column header + checkboxes (run once) ─────────────

function setupCheckboxes() {
  var sheet = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(FICSAVE_TAB);
  if (!sheet) { showAlert('Tab "' + FICSAVE_TAB + '" not found.'); return; }

  var lastRow = sheet.getLastRow();

  // Set header
  sheet.getRange(1, SELECT_COL).setValue('Move to Fics?');

  if (lastRow > 1) {
    sheet.getRange(2, SELECT_COL, lastRow - 1, 1).insertCheckboxes();
  }

  showAlert('Checkboxes added! You\'re all set. Run "Refresh Checkboxes" after future imports to add boxes to new rows.');
}


// ── Refresh checkboxes on any rows missing them ───────────────────────────

function refreshCheckboxes() {
  refreshCheckboxes_();
  showAlert('Checkboxes refreshed.');
}

function refreshCheckboxes_() {
  var sheet = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(FICSAVE_TAB);
  if (!sheet) return;
  var lastRow = sheet.getLastRow();
  if (lastRow < 2) return;
  sheet.getRange(2, SELECT_COL, lastRow - 1, 1).insertCheckboxes();
}


// ── Helpers ───────────────────────────────────────────────────────────────

function getExistingUrls(sheet) {
  var set     = {};
  var lastRow = sheet.getLastRow();
  if (lastRow < 2) return set;
  var values  = sheet.getRange(2, AO3_COL, lastRow - 1, 1).getValues();
  values.forEach(function (row) {
    var u = (row[0] || '').toString().trim().toLowerCase();
    if (u) set[u] = true;
  });
  // Return object used as a pseudo-Set (compatible with older Apps Script engine)
  set.has = function(v) { return !!this[v]; };
  set.add = function(v) { this[v] = true; };
  return set;
}

function jsonResponse(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}

function showAlert(msg) {
  SpreadsheetApp.getUi().alert(msg);
}


// ── Menu (runs automatically when spreadsheet opens) ──────────────────────

function onOpen() {
  SpreadsheetApp.getUi()
    .createMenu('FicSave')
    .addItem('Remove Duplicates', 'removeDuplicates')
    .addItem('Move Selected to Fics', 'moveSelectedToFics')
    .addSeparator()
    .addItem('Setup Checkboxes (first time only)', 'setupCheckboxes')
    .addItem('Refresh Checkboxes (after new imports)', 'refreshCheckboxes')
    .addToUi();
}
