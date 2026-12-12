from unittest.mock import Mock

import gspread

from scripts.export_sheets import write_rows


def test_sheets_export_updates_both_tabs_and_clears_old_report_values() -> None:
    spreadsheet = Mock(spec=gspread.Spreadsheet)
    spreadsheet.worksheet.side_effect = [
        Mock(id=100, row_count=100, col_count=10),
        gspread.WorksheetNotFound("CSROI Deals"),
    ]
    spreadsheet.add_worksheet.return_value = Mock(id=200, row_count=1, col_count=1)

    write_rows(
        spreadsheet,
        {
            "CSROI Cases": [["Кейс", "ROI, %"], ["=Case", None], ["Case B", 10.5]],
            "CSROI Deals": [["Предмет"]],
        },
    )

    spreadsheet.add_worksheet.assert_called_once_with("CSROI Deals", rows=1, cols=1)
    spreadsheet.batch_update.assert_called_once()
    cases, deals = spreadsheet.batch_update.call_args.args[0]["requests"]
    cases = cases["updateCells"]
    assert cases["range"] == {"sheetId": 100, "startColumnIndex": 0, "endColumnIndex": 2}
    assert cases["fields"] == "userEnteredValue"
    assert cases["rows"][1]["values"] == [{"userEnteredValue": {"stringValue": "=Case"}}, {}]
    assert cases["rows"][2]["values"][1] == {"userEnteredValue": {"numberValue": 10.5}}
    assert deals["updateCells"]["range"]["sheetId"] == 200
    assert len(deals["updateCells"]["rows"]) == 1
