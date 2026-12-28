Option Explicit

' Tool hire - charges and overdue list
' first version 2011 Graham, overdue sheet added by Nicky 2017
' Charge: full weeks at the week rate, odd days at the day rate but never more than another week.
' Out on Friday and back on Monday is one day.

Private Function HireDays(ByVal dtOut As Date, ByVal dtBack As Date) As Long
    HireDays = dtBack - dtOut
    If HireDays = 3 And Weekday(dtOut) = vbFriday Then HireDays = 1
    If HireDays < 1 Then HireDays = 1       'same day back
End Function

Private Function HireCharge(ByVal lDays As Long, ByVal cDay As Currency, ByVal cWeek As Currency) As Currency
    Dim cOdd As Currency
    cOdd = (lDays Mod 7) * cDay
    If cOdd > cWeek Then cOdd = cWeek
    HireCharge = (lDays \ 7) * cWeek + cOdd
End Function

Sub UpdateHires()
    Dim wsH As Worksheet
    Dim rngTools As Range
    Dim vDay As Variant
    Dim r As Long, lr As Long, lDays As Long, lUnknown As Long
    Dim cTotal As Currency, cChg As Currency
    Dim dtTo As Date

    Set wsH = Worksheets("Hires")
    Set rngTools = Worksheets("Tools").Range("A1").CurrentRegion
    If wsH.AutoFilterMode Then wsH.AutoFilterMode = False
    lr = wsH.Cells(wsH.Rows.Count, "A").End(xlUp).Row

    For r = 5 To lr
        If IsDate(wsH.Cells(r, 5).Value) Then
            If IsEmpty(wsH.Cells(r, 7).Value) Then
                dtTo = Date
                If wsH.Cells(r, 6).Value < Date Then
                    wsH.Cells(r, 10).Value = "OVERDUE"
                Else
                    wsH.Cells(r, 10).Value = "Out"
                End If
            Else
                dtTo = wsH.Cells(r, 7).Value
                wsH.Cells(r, 10).Value = "Back"
            End If
            lDays = HireDays(wsH.Cells(r, 5).Value, dtTo)
            wsH.Cells(r, 8).Value = lDays

            vDay = Application.VLookup(Trim(wsH.Cells(r, 4).Value), rngTools, 3, False)
            If IsError(vDay) Then
                wsH.Cells(r, 9).Value = "no rate"
                lUnknown = lUnknown + 1
            Else
                cChg = HireCharge(lDays, vDay, Application.VLookup(Trim(wsH.Cells(r, 4).Value), rngTools, 4, False))
                wsH.Cells(r, 9).Value = cChg
                cTotal = cTotal + cChg
            End If
        End If
    Next r
    wsH.Range("I5:I" & lr).NumberFormat = "£#,##0.00"

    CopyOverdue wsH, lr

    MsgBox "Charges to date " & Format(cTotal, "£#,##0.00") & IIf(lUnknown > 0, vbCrLf & lUnknown & " tool code(s) not on the Tools sheet", ""), _
        vbInformation, "Hires"
End Sub

Private Sub CopyOverdue(wsH As Worksheet, ByVal lr As Long)
    Dim wsO As Worksheet
    Dim c As Range
    Dim lLast As Long

    Set wsO = Worksheets("Overdue")
    wsO.Rows("3:500").Delete
    If Application.WorksheetFunction.CountIf(wsH.Range("J5:J" & lr), "OVERDUE") = 0 Then
        wsO.Range("A3").Value = "Nothing overdue"
        Exit Sub
    End If

    With wsH.Range("A4:J" & lr)
        .AutoFilter Field:=10, Criteria1:="OVERDUE"
        .SpecialCells(xlCellTypeVisible).Copy Destination:=wsO.Range("A3")
        .AutoFilter
    End With

    With wsO
        lLast = .Cells(.Rows.Count, 1).End(xlUp).Row
        .Columns("J").ClearContents         'they are all overdue
        .Range("J3").Value = "Days late"
        For Each c In .Range("J4:J" & lLast)
            c.Value = Date - c.Offset(0, -4).Value
            If c.Value > 14 Then c.EntireRow.Range("A1:J1").Interior.Color = RGB(255, 192, 0)
        Next c
        .Range("J4:J" & lLast).NumberFormat = "0"
        .Range("A3:J" & lLast).Sort Key1:=.Range("J3"), Order1:=xlDescending, _
            Key2:=.Range("B3"), Order2:=xlAscending, Header:=xlYes
        .Range("G:G").Delete                'date back, always empty here
        .Range("A1").Value = "Overdue tools at " & Format(Date, "dd mmm yyyy")
    End With
End Sub
