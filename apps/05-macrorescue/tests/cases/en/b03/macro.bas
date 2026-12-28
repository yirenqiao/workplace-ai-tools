Option Explicit
Option Compare Text

'================================================================
' Works skittles league - builds the table from the results sheet
' 2 pts a win, 1 a draw. Level on points: pins difference, then
' pins for, then alphabetical (AGM Sept 2012)
' Steve Rudge, Toolroom
'================================================================

Private Type TeamRec
    TeamName As String
    Played As Integer
    Won As Integer
    Drawn As Integer
    Lost As Integer
    PinsFor As Long
    PinsAgst As Long
    Points As Integer
End Type

Private Teams() As TeamRec
Private NoTeams As Integer

Private Function TeamIndex(ByVal nm As String) As Integer
    Dim i As Integer
    nm = Application.WorksheetFunction.Trim(nm)
    For i = 1 To NoTeams
        If Teams(i).TeamName = nm Then
            TeamIndex = i
            Exit Function
        End If
    Next i
    NoTeams = NoTeams + 1
    ReDim Preserve Teams(1 To NoTeams)
    Teams(NoTeams).TeamName = nm
    TeamIndex = NoTeams
End Function

Private Sub AddResult(ByVal idx As Integer, ByVal pf As Long, ByVal pa As Long)
    With Teams(idx)
        .Played = .Played + 1
        .PinsFor = .PinsFor + pf
        .PinsAgst = .PinsAgst + pa
        If pf > pa Then
            .Won = .Won + 1
            .Points = .Points + 2
        ElseIf pf = pa Then
            .Drawn = .Drawn + 1
            .Points = .Points + 1
        Else
            .Lost = .Lost + 1
        End If
    End With
End Sub

Private Function Better(a As TeamRec, b As TeamRec) As Boolean
    ' True if a goes above b
    If a.Points <> b.Points Then
        Better = a.Points > b.Points
    ElseIf a.PinsFor - a.PinsAgst <> b.PinsFor - b.PinsAgst Then
        Better = (a.PinsFor - a.PinsAgst) > (b.PinsFor - b.PinsAgst)
    ElseIf a.PinsFor <> b.PinsFor Then
        Better = a.PinsFor > b.PinsFor
    Else
        Better = a.TeamName < b.TeamName
    End If
End Function

Sub MakeTable()
    Dim wsR As Worksheet, wsT As Worksheet
    Dim r As Long, i As Integer, j As Integer
    Dim h As Integer, a As Integer
    Dim tmp As TeamRec
    Dim played As Integer, postponed As Integer

    NoTeams = 0
    Erase Teams
    Set wsR = Sheets("Results")
    Set wsT = Sheets("Table")

    For r = 5 To wsR.Cells(wsR.Rows.Count, "C").End(xlUp).Row
        If Len(wsR.Cells(r, "C").Value) > 0 Then
            h = TeamIndex(wsR.Cells(r, "C").Value)
            a = TeamIndex(wsR.Cells(r, "F").Value)
            If IsNumeric(wsR.Cells(r, "D").Value) And Not IsEmpty(wsR.Cells(r, "D").Value) Then
                AddResult h, wsR.Cells(r, "D").Value, wsR.Cells(r, "E").Value
                AddResult a, wsR.Cells(r, "E").Value, wsR.Cells(r, "D").Value
                played = played + 1
            ElseIf wsR.Cells(r, "D").Value = "p" Then
                postponed = postponed + 1
            End If
        End If
    Next r

    ' put them in order
    For i = 1 To NoTeams - 1
        For j = i + 1 To NoTeams
            If Better(Teams(j), Teams(i)) Then
                tmp = Teams(i)
                Teams(i) = Teams(j)
                Teams(j) = tmp
            End If
        Next j
    Next i

    With wsT
        .Range("A4:J40").ClearContents
        .Range("A4:J40").Interior.ColorIndex = xlNone
        .Range("A4:J40").Borders.LineStyle = xlNone
        For i = 1 To NoTeams
            .Cells(i + 3, 1).Value = i
            .Cells(i + 3, 2).Value = Teams(i).TeamName
            .Cells(i + 3, 3).Value = Teams(i).Played
            .Cells(i + 3, 4).Value = Teams(i).Won
            .Cells(i + 3, 5).Value = Teams(i).Drawn
            .Cells(i + 3, 6).Value = Teams(i).Lost
            .Cells(i + 3, 7).Value = Teams(i).PinsFor
            .Cells(i + 3, 8).Value = Teams(i).PinsAgst
            .Cells(i + 3, 9).Value = Teams(i).PinsFor - Teams(i).PinsAgst
            .Cells(i + 3, 10).Value = Teams(i).Points
        Next i
        .Range("I4").Resize(NoTeams, 1).NumberFormat = "+0;-0;0"
        .Range("A4:J4").Interior.ColorIndex = 35        'leaders
        .Range("A" & NoTeams + 3).Resize(1, 10).Interior.ColorIndex = 38    'wooden spoon
        .Range("A4").Resize(NoTeams, 10).Borders.LineStyle = xlContinuous
        .Range("A2").Value = "After " & played & " matches, " & postponed & " postponed"
    End With
    wsT.Activate
End Sub
