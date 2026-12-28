Option Explicit

' Bradford Factor for everybody on the Absence sheet, rolling 52 weeks
' score = spells x spells x days lost
' J Tranter, HR, March 2016

Const STAGE1 As Long = 50
Const STAGE2 As Long = 200
Const STAGE3 As Long = 500

Sub BradfordScores()
    Dim wsAbs As Worksheet, wsBrad As Worksheet
    Dim dic As Object
    Dim r As Long, lngLast As Long, lngOut As Long, n As Long
    Dim strNo As String
    Dim dtFrom As Date

    Set wsAbs = ThisWorkbook.Worksheets("Absence")
    Set wsBrad = ThisWorkbook.Worksheets("Bradford")
    Set dic = CreateObject("Scripting.Dictionary")

    wsBrad.Range("A5:F300").Clear
    dtFrom = DateAdd("ww", -52, Date)
    wsBrad.Range("B2").Value = dtFrom
    n = 4
    lngLast = wsAbs.Cells(wsAbs.Rows.Count, 1).End(xlUp).Row

    For r = 4 To lngLast
        strNo = Trim(CStr(wsAbs.Cells(r, 1).Value))
        If strNo = "" Or Not IsDate(wsAbs.Cells(r, 4).Value) Then GoTo NextRow
        If wsAbs.Cells(r, 4).Value < dtFrom Then GoTo NextRow
        Select Case LCase(Trim(wsAbs.Cells(r, 7).Value))
            Case "maternity related", "hospital appt", "bereavement"
                GoTo NextRow        'not counted, policy 7.4
        End Select
        If Not dic.Exists(strNo) Then
            n = n + 1
            dic.Add strNo, n
            wsBrad.Cells(n, 1).Value = wsAbs.Cells(r, 1).Value
            wsBrad.Cells(n, 2).Value = Trim(wsAbs.Cells(r, 2).Value)
        End If
        lngOut = dic(strNo)
        wsBrad.Cells(lngOut, 3).Value = wsBrad.Cells(lngOut, 3).Value + 1
        wsBrad.Cells(lngOut, 4).Value = wsBrad.Cells(lngOut, 4).Value + Val(wsAbs.Cells(r, 6).Value)
NextRow:
    Next r

    For r = 5 To n
        wsBrad.Cells(r, 5).Value = wsBrad.Cells(r, 3).Value ^ 2 * wsBrad.Cells(r, 4).Value
        Select Case wsBrad.Cells(r, 5).Value
            Case Is >= STAGE3: wsBrad.Cells(r, 6).Value = "Stage 3 - see HR"
            Case Is >= STAGE2: wsBrad.Cells(r, 6).Value = "Stage 2 - formal meeting"
            Case Is >= STAGE1: wsBrad.Cells(r, 6).Value = "Stage 1 - informal chat"
        End Select
    Next r
    wsBrad.Range("A4:F" & n).Sort Key1:=wsBrad.Range("E4"), Order1:=xlDescending, _
        Key2:=wsBrad.Range("B4"), Order2:=xlAscending, Header:=xlYes
    MsgBox n - 4 & " employees scored since " & Format(dtFrom, "dd/mm/yyyy"), vbInformation, "Bradford"
End Sub
