Option Explicit

' Gift Aid schedule for the HMRC online claim           Peter W, treasurer, Jan 2019
' HMRC want the date as TEXT dd/mm/yy, and no pound signs anywhere.

Sub BuildGiftAidSchedule()
    Dim wsDon As Worksheet, wsSch As Worksheet
    Dim rngDonors As Range, rngHit As Range
    Dim lngRow As Long, lngOut As Long, lngProblems As Long
    Dim dblTotal As Double

    Set wsDon = Worksheets("Donations")
    Set wsSch = Worksheets("HMRC schedule")
    Set rngDonors = Worksheets("Donors").Range("A2:A" & Worksheets("Donors").Cells(Rows.Count, 1).End(xlUp).Row)

    ' take the previous claim off
    wsSch.Range("A6:J1005").ClearContents
    lngOut = 6

    For lngRow = 2 To wsDon.Cells(Rows.Count, 2).End(xlUp).Row
        If wsDon.Cells(lngRow, 2).Value <> "" And wsDon.Cells(lngRow, 6).Value <> "Claimed" Then
            Set rngHit = rngDonors.Find(What:=Trim(wsDon.Cells(lngRow, 2).Value), LookIn:=xlValues, LookAt:=xlWhole, MatchCase:=False)
            If rngHit Is Nothing Then
                wsDon.Cells(lngRow, 6).Value = "Donor not on list"
                lngProblems = lngProblems + 1
            ElseIf UCase(Left(rngHit.Offset(0, 6).Value, 1)) <> "Y" Then
                wsDon.Cells(lngRow, 6).Value = "No declaration"
                lngProblems = lngProblems + 1
            ElseIf CDbl(wsDon.Cells(lngRow, 3).Value) > 0 Then
                wsSch.Cells(lngOut, 1).Value = lngOut - 5
                wsSch.Cells(lngOut, 2).Value = Replace(rngHit.Offset(0, 1).Value, ".", "")
                wsSch.Cells(lngOut, 3).Value = StrConv(Trim(rngHit.Offset(0, 2).Value), vbProperCase)
                wsSch.Cells(lngOut, 4).Value = StrConv(Trim(rngHit.Offset(0, 3).Value), vbProperCase)
                wsSch.Cells(lngOut, 5).Value = HouseNo(rngHit.Offset(0, 4).Value)
                wsSch.Cells(lngOut, 6).Value = TidyPostcode(rngHit.Offset(0, 5).Value)
                If InStr(1, wsDon.Cells(lngRow, 5).Value, "sponsor", vbTextCompare) > 0 Then wsSch.Cells(lngOut, 8).Value = "Yes"
                wsSch.Cells(lngOut, 9).NumberFormat = "@"
                wsSch.Cells(lngOut, 9).Value = Format(wsDon.Cells(lngRow, 1).Value, "dd/mm/yy")
                wsSch.Cells(lngOut, 10).Value = CDbl(wsDon.Cells(lngRow, 3).Value)
                dblTotal = dblTotal + CDbl(wsDon.Cells(lngRow, 3).Value)
                wsDon.Cells(lngRow, 6).Value = "Claimed"
                lngOut = lngOut + 1
            End If
        End If
    Next lngRow

    wsSch.Range("J6:J" & lngOut).NumberFormat = "0.00"
    wsSch.Range("J3").Value = dblTotal
    MsgBox lngOut - 6 & " donations, " & Format(dblTotal, "£#,##0.00") & vbCrLf & _
           "Tax to claim back: " & Format(dblTotal * 0.25, "£#,##0.00") & vbCrLf & _
           lngProblems & " could not be claimed, see column F", vbInformation, "Gift Aid"
End Sub

Private Function HouseNo(ByVal strAddress As String) As String
    ' number if there is one, otherwise the name of the house
    strAddress = Trim(strAddress)
    If strAddress Like "#*" Then
        HouseNo = Split(Replace(strAddress, ",", " "), " ")(0)
    Else
        HouseNo = Split(strAddress & ",", ",")(0)
    End If
End Function

Private Function TidyPostcode(ByVal strPC As String) As String
    strPC = UCase(Replace(strPC, " ", ""))
    If Len(strPC) > 4 Then strPC = Left(strPC, Len(strPC) - 3) & " " & Right(strPC, 3)
    TidyPostcode = strPC
End Function
