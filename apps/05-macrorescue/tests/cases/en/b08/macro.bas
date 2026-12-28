Option Explicit
' Electric recharge to the units - quarterly
' unit rate, standing charge and dates are on the Tariff sheet

Sub ElectricRecharge()
    Dim wsT As Worksheet
    Dim r As Long, last As Long, used As Long
    Dim nDays As Integer
    Dim rate As Double
    Dim energy As Currency, sc As Currency, vat As Currency

    Set wsT = Worksheets("Tariff")
    nDays = DateDiff("d", wsT.Range("B2").Value, wsT.Range("B3").Value) + 1
    rate = wsT.Range("B4").Value / 100              'pence to pounds
    sc = Round(nDays * wsT.Range("B5").Value / 100, 2)

    With Worksheets("Readings")
        last = .Cells(.Rows.Count, "C").End(xlUp).Row
        .Range("G5:M" & last + 5).ClearContents
        .Range("A5:M" & last).Interior.Pattern = xlNone
        For r = 5 To last
            If .Cells(r, 3).Value <> "" Then
                If .Cells(r, 5).Value = "" Or Not IsNumeric(.Cells(r, 5).Value) Then
                    'no access - charge the same as last quarter
                    used = .Cells(r, 6).Value
                    .Cells(r, 8).Value = "E"
                    .Range("A" & r & ":M" & r).Interior.Color = RGB(255, 242, 204)
                Else
                    used = .Cells(r, 5).Value - .Cells(r, 4).Value
                    'meter has gone round the clock
                    If used < 0 Then used = used + 10 ^ Len(CStr(.Cells(r, 4).Value))
                    .Cells(r, 8).Value = "A"
                    If .Cells(r, 6).Value > 0 And used > 2 * .Cells(r, 6).Value Then
                        .Cells(r, 13).Value = "Check - was " & Format(.Cells(r, 6).Value, "#,##0")
                    End If
                End If
                energy = Round(used * rate, 2)
                vat = Round((energy + sc) * wsT.Range("B6").Value, 2)
                .Cells(r, 7).Value = used
                .Cells(r, 9).Value = energy
                .Cells(r, 10).Value = sc
                .Cells(r, 11).Value = vat
                .Cells(r, 12).Value = energy + sc + vat
            End If
        Next r
        .Range("I" & last + 2 & ":L" & last + 2).Formula = "=SUM(I5:I" & last & ")"
        .Range("I5:L" & last + 2).NumberFormat = "#,##0.00"
        .Range("A2").Value = Format(wsT.Range("B2").Value, "d mmm") & " to " & _
            Format(wsT.Range("B3").Value, "d mmm yyyy") & " (" & nDays & " days)"
    End With
    MsgBox "Recharge worked out, please look at the yellow ones.", vbInformation
End Sub
