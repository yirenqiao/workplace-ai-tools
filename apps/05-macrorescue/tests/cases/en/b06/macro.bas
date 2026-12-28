Option Explicit

' CIS deductions and monthly return
' R. Whitcombe (temp, accounts) Oct 2013
' 1. works out the tax on every payment in the tax month (6th to 5th)
' 2. lists the subcontractors on the Return sheet

Const FIRST_ROW As Long = 5
Const RET_ROW As Long = 7
Const RATE_NET As Double = 0.2
Const RATE_UNMATCHED As Double = 0.3

Dim mdtStart As Date
Dim mdtEnd As Date

Private Function TaxMonthEnd(ByVal d As Date) As Date
    If Day(d) <= 5 Then
        TaxMonthEnd = DateSerial(Year(d), Month(d), 5)
    Else
        TaxMonthEnd = DateSerial(Year(d), Month(d) + 1, 5)
    End If
End Function

Private Function SubbieRow(ByVal sName As String) As Long
    ' row on the Subbies sheet, 0 if we have not got them
    Dim rngHit As Range
    Set rngHit = Worksheets("Subbies").Columns(1).Find(What:=Trim(sName), LookIn:=xlValues, _
        LookAt:=xlWhole, MatchCase:=False)
    If Not rngHit Is Nothing Then SubbieRow = rngHit.Row
End Function

Private Function CISRate(ByVal lRow As Long) As Double
    If lRow = 0 Then
        CISRate = RATE_UNMATCHED
        Exit Function
    End If
    Select Case UCase(Left(Trim(Worksheets("Subbies").Cells(lRow, 3).Value), 1))
        Case "G"
            CISRate = 0
        Case "N"
            CISRate = RATE_NET
        Case Else
            CISRate = RATE_UNMATCHED
    End Select
End Function

Public Sub CIS_Month()
    Dim sAns As String
    Dim lDone As Long

    sAns = InputBox("Tax month ending 5th of which month? (mm/yyyy)", "CIS", _
        Format(TaxMonthEnd(Date), "mm/yyyy"))
    If Not sAns Like "##/####" Then
        MsgBox "Please type the month like 07/2013", vbExclamation, "CIS"
        Exit Sub
    End If
    mdtEnd = DateSerial(CInt(Right(sAns, 4)), CInt(Left(sAns, 2)), 5)
    mdtStart = DateAdd("m", -1, mdtEnd) + 1

    Application.ScreenUpdating = False
    lDone = DeductTax()
    If lDone > 0 Then BuildReturn
    Application.ScreenUpdating = True
    MsgBox lDone & " payments from " & Format(mdtStart, "dd/mm/yy") & " to " & _
        Format(mdtEnd, "dd/mm/yy"), vbInformation, "CIS"
End Sub

Private Function DeductTax() As Long
    Dim r As Long, lLast As Long, n As Long
    Dim dLabour As Double, dRate As Double, dTax As Double

    With Worksheets("Payments")
        lLast = .Cells(.Rows.Count, 2).End(xlUp).Row
        For r = FIRST_ROW To lLast
            If IsDate(.Cells(r, 1).Value) Then
                If .Cells(r, 1).Value >= mdtStart And .Cells(r, 1).Value <= mdtEnd Then
                    dLabour = .Cells(r, 4).Value - .Cells(r, 5).Value
                    dRate = CISRate(SubbieRow(.Cells(r, 2).Value))
                    dTax = Application.WorksheetFunction.Round(dLabour * dRate, 2)
                    .Cells(r, 6).Value = dLabour
                    .Cells(r, 7).Value = dRate
                    .Cells(r, 8).Value = dTax
                    .Cells(r, 9).Value = .Cells(r, 4).Value - dTax
                    n = n + 1
                End If
            End If
        Next r
        .Range("F" & FIRST_ROW & ":F" & lLast).NumberFormat = "#,##0.00"
        .Range("G" & FIRST_ROW & ":G" & lLast).NumberFormat = "0%"
        .Range("H" & FIRST_ROW & ":I" & lLast).NumberFormat = "#,##0.00"
    End With
    DeductTax = n
End Function

Private Sub BuildReturn()
    Dim wsP As Worksheet, wsR As Worksheet
    Dim r As Long, lOut As Long, lSub As Long
    Dim sName As String
    Dim vPos As Variant

    Set wsP = Worksheets("Payments")
    Set wsR = Worksheets("Return")
    wsR.Rows(RET_ROW & ":200").Delete
    wsR.Range("A2").Value = "Month ended " & Format(mdtEnd, "d mmmm yyyy")
    wsR.Range("B4").Value = DateSerial(Year(mdtEnd), Month(mdtEnd), 19)
    lOut = RET_ROW - 1

    For r = FIRST_ROW To wsP.Cells(wsP.Rows.Count, 2).End(xlUp).Row
        If wsP.Cells(r, 1).Value >= mdtStart And wsP.Cells(r, 1).Value <= mdtEnd Then
            sName = Trim(wsP.Cells(r, 2).Value)
            vPos = Application.Match(sName, wsR.Range("A1:A" & lOut), 0)
            If IsError(vPos) Then
                lOut = lOut + 1
                vPos = lOut
                lSub = SubbieRow(sName)
                wsR.Cells(lOut, 1).Value = sName
                If lSub = 0 Then
                    wsR.Cells(lOut, 2).Value = "NOT SET UP"
                    wsR.Range("A" & lOut & ":F" & lOut).Interior.Color = vbYellow
                Else
                    wsR.Cells(lOut, 2).NumberFormat = "@"
                    wsR.Cells(lOut, 2).Value = Worksheets("Subbies").Cells(lSub, 2).Value
                End If
            End If
            wsR.Cells(vPos, 3).Value = wsR.Cells(vPos, 3).Value + wsP.Cells(r, 4).Value
            wsR.Cells(vPos, 4).Value = wsR.Cells(vPos, 4).Value + wsP.Cells(r, 5).Value
            wsR.Cells(vPos, 5).Value = wsR.Cells(vPos, 5).Value + wsP.Cells(r, 8).Value
        End If
    Next r

    With wsR
        .Range("A" & RET_ROW & ":F" & lOut).Sort Key1:=.Range("A" & RET_ROW), Order1:=xlAscending, Header:=xlNo
        .Range("F" & RET_ROW & ":F" & lOut).FormulaR1C1 = "=RC3-RC5"
        .Cells(lOut + 1, 1).Value = "Total"
        .Range("C" & lOut + 1 & ":F" & lOut + 1).Formula = "=SUM(C" & RET_ROW & ":C" & lOut & ")"
        .Range("A" & lOut + 1 & ":F" & lOut + 1).Font.Bold = True
        .Range("A" & lOut + 1 & ":F" & lOut + 1).Borders(xlEdgeTop).LineStyle = xlContinuous
        .Range("C" & RET_ROW & ":F" & lOut + 1).NumberFormat = "#,##0.00"
    End With
End Sub
