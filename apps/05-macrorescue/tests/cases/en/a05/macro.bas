Sub SaveForUpload()
'Makes the csv for the pension website - KB 03/2018
'the file has to be called NEST_ and the date
    Dim fName As String

    fName = "C:\Payroll\Pension\NEST_" & Format(Date, "yyyymmdd") & ".csv"
    Sheets("Upload").Copy
    ActiveSheet.Rows(1).Delete              'title is not allowed in the file
    Application.DisplayAlerts = False
    ActiveWorkbook.SaveAs Filename:=fName, FileFormat:=xlCSV, Local:=True
    ActiveWorkbook.Close SaveChanges:=False
    Application.DisplayAlerts = True

    Sheets("Control").Range("B4").Value = fName
    Sheets("Control").Range("B5").Value = Now
    MsgBox "File saved: " & fName
End Sub
