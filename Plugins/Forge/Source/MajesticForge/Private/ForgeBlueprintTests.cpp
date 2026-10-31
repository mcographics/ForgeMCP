#include "ForgeBlueprintTests.h"

#include "Editor.h"
#include "HAL/FileManager.h"
#include "HAL/PlatformTime.h"
#include "Misc/AutomationTest.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Interfaces/IPluginManager.h"
#include "Serialization/JsonSerializer.h"
#include "Serialization/JsonWriter.h"

namespace
{
struct FApprovedBlueprintTest
{
    const TCHAR* Id;
    const TCHAR* RegistryName;
    const TCHAR* DisplayName;
    const TCHAR* Fixture;
};

const FApprovedBlueprintTest ApprovedTests[] =
{
    { TEXT("large_graph_inspection"), TEXT("FForgeBlueprintLargeInspectionTest"),
      TEXT("ForgeMCP.BlueprintInspection.LargeGraphPaginationAndTrace"),
      TEXT("Transient 1,001-node Blueprint fixture; no Content package saved.") },
    { TEXT("scoped_patch_journal"), TEXT("FForgeScopedBlueprintPatchTest"),
      TEXT("ForgeMCP.BlueprintPatches.ScopedPrimitiveJournal"),
      TEXT("Unique /Game/ForgeMCPTests/BlueprintPatches disposable package; test verifies restoration and disk bytes.") },
};

const FApprovedBlueprintTest* FindTest(const FString& Id)
{
    for (const FApprovedBlueprintTest& Test : ApprovedTests)
        if (Id == Test.Id) return &Test;
    return nullptr;
}

FString EditorWorldPath()
{
    if (!GEditor) return FString();
    UWorld* World = GEditor->GetEditorWorldContext().World();
    return World ? World->GetPathName() : FString();
}

bool IsApprovedDevProject(FString& OutProjectFile)
{
    OutProjectFile = FPaths::ConvertRelativePathToFull(FPaths::GetProjectFilePath());
    if (FPaths::GetBaseFilename(OutProjectFile) != TEXT("ForgeMCPDev")) return false;
    const TSharedPtr<IPlugin> Plugin = IPluginManager::Get().FindPlugin(TEXT("MajesticForge"));
    return Plugin.IsValid() && FPaths::IsUnderDirectory(
        FPaths::ConvertRelativePathToFull(Plugin->GetBaseDir()),
        FPaths::ConvertRelativePathToFull(FPaths::ProjectDir()));
}
}

bool FForgeBlueprintTests::Handle(const FString& Command, const TSharedRef<FJsonObject>& Args,
    TSharedRef<FJsonObject> Data, FString& OutErrorCode, FString& OutErrorMessage)
{
    auto Fail = [&](const TCHAR* Code, const TCHAR* Message)
    {
        OutErrorCode = Code;
        OutErrorMessage = Message;
        return false;
    };

    if (Command == TEXT("blueprint_test_preview"))
    {
        const FString TestId = Args->GetStringField(TEXT("test_id"));
        const FApprovedBlueprintTest* Test = FindTest(TestId);
        if (!Test) return Fail(TEXT("test_not_allowlisted"), TEXT("Only the two registered ForgeMCP disposable Blueprint tests can be previewed."));
        FString CurrentProjectFile;
        if (!IsApprovedDevProject(CurrentProjectFile))
            return Fail(TEXT("project_not_allowed"), TEXT("This test interface is restricted to the project-local ForgeMCPDev Editor."));
        if (!GEditor || !GEditor->GetEditorWorldContext().World())
            return Fail(TEXT("invalid_context"), TEXT("A live Editor world is required."));
        if (GEditor->PlayWorld)
            return Fail(TEXT("invalid_context"), TEXT("Blueprint automation tests cannot start during PIE."));
        if (bRunning || GIsAutomationTesting || FAutomationTestFramework::Get().GetCurrentTest())
            return Fail(TEXT("automation_busy"), TEXT("An Unreal automation test is already active."));
        FAutomationTestFramework& Framework = FAutomationTestFramework::Get();
        // UE's registry is keyed by the C++ test class name; the dotted path is the display name.
        if (!Framework.ContainsTest(Test->RegistryName))
            return Fail(TEXT("test_unavailable"), TEXT("The allowlisted native automation test is not registered in this build."));

        const double Now = FPlatformTime::Seconds();
        for (auto It = Previews.CreateIterator(); It; ++It)
            if (It.Value().ExpiresAt <= Now) It.RemoveCurrent();
        if (Previews.Num() >= 16) return Fail(TEXT("preview_limit"), TEXT("Too many pending Blueprint test previews."));

        const FString PreviewId = FGuid::NewGuid().ToString(EGuidFormats::Digits);
        Previews.Add(PreviewId, { TestId, EditorWorldPath(), CurrentProjectFile, Now + 300.0 });
        Data->SetStringField(TEXT("preview_id"), PreviewId);
        Data->SetStringField(TEXT("test_id"), TestId);
        Data->SetStringField(TEXT("test_name"), Test->DisplayName);
        Data->SetStringField(TEXT("fixture_scope"), Test->Fixture);
        Data->SetStringField(TEXT("editor_world"), EditorWorldPath());
        Data->SetStringField(TEXT("project_file"), CurrentProjectFile);
        Data->SetNumberField(TEXT("expires_in_seconds"), 300.0);
        Data->SetBoolField(TEXT("arbitrary_test_names_allowed"), false);
        Data->SetBoolField(TEXT("console_execution_available"), false);
        Data->SetBoolField(TEXT("test_writes_fixture"), TestId == TEXT("scoped_patch_journal"));
        Data->SetStringField(TEXT("required_confirmation"), PreviewId);
        return true;
    }

    if (Command == TEXT("blueprint_test_start"))
    {
        const FString PreviewId = Args->GetStringField(TEXT("preview_id"));
        if (PreviewId.IsEmpty() || Args->GetStringField(TEXT("confirmation")) != PreviewId)
            return Fail(TEXT("confirmation_required"), TEXT("confirmation must equal the reviewed preview_id."));
        FPreview Preview;
        if (!Previews.RemoveAndCopyValue(PreviewId, Preview) || Preview.ExpiresAt <= FPlatformTime::Seconds())
            return Fail(TEXT("preview_not_found"), TEXT("The preview is expired, consumed, or unknown."));
        const FApprovedBlueprintTest* Test = FindTest(Preview.TestId);
        if (!Test) return Fail(TEXT("test_not_allowlisted"), TEXT("The reviewed test is no longer allowlisted."));
        FString CurrentProjectFile;
        if (!IsApprovedDevProject(CurrentProjectFile) || CurrentProjectFile != Preview.ProjectFile)
            return Fail(TEXT("project_not_allowed"), TEXT("The running project changed or is not the approved ForgeMCPDev project."));
        if (!GEditor || !GEditor->GetEditorWorldContext().World() || EditorWorldPath() != Preview.WorldPath)
            return Fail(TEXT("stale_preview"), TEXT("The active Editor world changed after test preview."));
        if (GEditor->PlayWorld || bRunning || GIsAutomationTesting || FAutomationTestFramework::Get().GetCurrentTest())
            return Fail(TEXT("invalid_context"), TEXT("PIE or another automation test prevents this test from starting."));

        FAutomationTestFramework& Framework = FAutomationTestFramework::Get();
        if (!Framework.ContainsTest(Test->RegistryName))
            return Fail(TEXT("test_unavailable"), TEXT("The reviewed native automation test is not registered."));

        RunId = FGuid::NewGuid().ToString(EGuidFormats::Digits);
        TestName = Test->DisplayName;
        ProjectFile = CurrentProjectFile;
        State = TEXT("running");
        EvidencePath = FPaths::Combine(FPaths::ProjectSavedDir(), TEXT("ForgeMCP"), TEXT("BlueprintTests"), RunId + TEXT(".json"));
        ErrorMessage.Reset();
        Events.Reset();
        bEventsTruncated = false;
        ErrorCount = 0;
        WarningCount = 0;
        bSucceeded = false;
        bRunning = true;
        StartedAt = FPlatformTime::Seconds();
        Deadline = StartedAt + 900.0;

        Framework.StartTestByName(Test->RegistryName, 0, Test->DisplayName);
        const FAutomationTestBase* CurrentTest = Framework.GetCurrentTest();
        if (!GIsAutomationTesting || CurrentTest == nullptr || CurrentTest->GetTestName() != Test->RegistryName ||
            CurrentTest->GetTestFullName() != Test->DisplayName)
        {
            bRunning = false;
            State = TEXT("failed_to_start");
            ErrorMessage = TEXT("Unreal Automation Framework did not start the exact allowlisted test.");
            Data->SetStringField(TEXT("run_id"), RunId);
            Data->SetStringField(TEXT("state"), State);
            Data->SetStringField(TEXT("error"), ErrorMessage);
            return true;
        }

        Data->SetStringField(TEXT("run_id"), RunId);
        Data->SetStringField(TEXT("test_name"), TestName);
        Data->SetStringField(TEXT("state"), State);
        Data->SetNumberField(TEXT("timeout_seconds"), 900.0);
        Data->SetStringField(TEXT("status_command"), TEXT("blueprint_test_status"));
        return true;
    }

    if (Command == TEXT("blueprint_test_status"))
    {
        const FString RequestedRunId = Args->GetStringField(TEXT("run_id"));
        if (RunId.IsEmpty() || RequestedRunId != RunId)
            return Fail(TEXT("run_not_found"), TEXT("No matching test run is active or retained in this Editor session."));
        return BuildResult(Data);
    }

    return Fail(TEXT("command_not_supported"), TEXT("Unsupported Blueprint test-runner command."));
}

void FForgeBlueprintTests::Tick()
{
    if (!bRunning) return;
    if (!IsInGameThread()) return;
    if (!GIsAutomationTesting)
    {
        Finish(false, TEXT("Unreal Automation Framework left test mode before the run completed."));
        return;
    }

    FAutomationTestFramework& Framework = FAutomationTestFramework::Get();
    Framework.ExecuteNetworkCommands();
    if (FPlatformTime::Seconds() >= Deadline)
    {
        if (FAutomationTestBase* CurrentTest = Framework.GetCurrentTest())
            CurrentTest->AddError(TEXT("ForgeMCP Blueprint test runner exceeded its 900 second limit."));
        Framework.DequeueAllCommands();
        FAutomationTestExecutionInfo Execution;
        Framework.StopTest(Execution);
        ErrorCount = Execution.GetErrorTotal();
        WarningCount = Execution.GetWarningTotal();
        for (const FAutomationExecutionEntry& Entry : Execution.GetEntries())
        {
            if (Events.Num() >= 128) { bEventsTruncated = true; break; }
            auto Row = MakeShared<FJsonObject>();
            FString EventMessage = Entry.Event.Context.IsEmpty() ? Entry.Event.Message :
                Entry.Event.Context + TEXT(": ") + Entry.Event.Message;
            if (!Entry.Filename.IsEmpty())
                EventMessage += FString::Printf(TEXT(" (%s:%d)"), *Entry.Filename, Entry.LineNumber);
            if (EventMessage.Len() > 1024) { EventMessage.LeftInline(1024); bEventsTruncated = true; }
            Row->SetStringField(TEXT("type"), Entry.Event.Type == EAutomationEventType::Error ? TEXT("error") :
                Entry.Event.Type == EAutomationEventType::Warning ? TEXT("warning") : TEXT("info"));
            Row->SetStringField(TEXT("message"), EventMessage);
            Events.Add(MakeShared<FJsonValueObject>(Row));
        }
        Finish(false, TEXT("Test stopped at the runner's 900 second limit."));
        return;
    }

    if (Framework.ExecuteLatentCommands())
    {
        FAutomationTestExecutionInfo Execution;
        const bool bSuccess = Framework.StopTest(Execution);
        ErrorCount = Execution.GetErrorTotal();
        WarningCount = Execution.GetWarningTotal();
        for (const FAutomationExecutionEntry& Entry : Execution.GetEntries())
        {
            if (Events.Num() >= 128) { bEventsTruncated = true; break; }
            auto Row = MakeShared<FJsonObject>();
            FString EventMessage = Entry.Event.Context.IsEmpty() ? Entry.Event.Message :
                Entry.Event.Context + TEXT(": ") + Entry.Event.Message;
            if (!Entry.Filename.IsEmpty())
                EventMessage += FString::Printf(TEXT(" (%s:%d)"), *Entry.Filename, Entry.LineNumber);
            if (EventMessage.Len() > 1024) { EventMessage.LeftInline(1024); bEventsTruncated = true; }
            Row->SetStringField(TEXT("type"), Entry.Event.Type == EAutomationEventType::Error ? TEXT("error") :
                Entry.Event.Type == EAutomationEventType::Warning ? TEXT("warning") : TEXT("info"));
            Row->SetStringField(TEXT("message"), EventMessage);
            Events.Add(MakeShared<FJsonValueObject>(Row));
        }
        Finish(bSuccess, FString());
    }
}

void FForgeBlueprintTests::Finish(bool bSuccess, const FString& Reason)
{
    bRunning = false;
    bSucceeded = bSuccess;
    State = bSuccess ? TEXT("passed") : TEXT("failed");
    ErrorMessage = Reason;
    DurationSeconds = FMath::Max(0.0, FPlatformTime::Seconds() - StartedAt);

    auto Report = MakeShared<FJsonObject>();
    Report->SetStringField(TEXT("run_id"), RunId);
    Report->SetStringField(TEXT("test_name"), TestName);
    Report->SetStringField(TEXT("project_file"), ProjectFile);
    Report->SetStringField(TEXT("state"), State);
    Report->SetNumberField(TEXT("duration_seconds"), DurationSeconds);
    Report->SetNumberField(TEXT("errors"), ErrorCount);
    Report->SetNumberField(TEXT("warnings"), WarningCount);
    Report->SetArrayField(TEXT("events"), Events);
    Report->SetBoolField(TEXT("events_truncated"), bEventsTruncated);
    Report->SetStringField(TEXT("finished_utc"), FDateTime::UtcNow().ToIso8601());
    if (!Reason.IsEmpty()) Report->SetStringField(TEXT("runner_error"), Reason);

    FString Json;
    const TSharedRef<TJsonWriter<>> Writer = TJsonWriterFactory<>::Create(&Json);
    if (FJsonSerializer::Serialize(Report, Writer))
    {
        IFileManager::Get().MakeDirectory(*FPaths::GetPath(EvidencePath), true);
        if (!FFileHelper::SaveStringToFile(Json, *EvidencePath))
            ErrorMessage = ErrorMessage.IsEmpty() ? TEXT("The test ended, but its evidence JSON could not be written.") : ErrorMessage + TEXT(" Evidence JSON write also failed.");
    }
    else
    {
        ErrorMessage = TEXT("The test ended, but result serialization failed.");
    }
}

bool FForgeBlueprintTests::BuildResult(TSharedRef<FJsonObject> OutData) const
{
    OutData->SetStringField(TEXT("run_id"), RunId);
    OutData->SetStringField(TEXT("test_name"), TestName);
    OutData->SetStringField(TEXT("project_file"), ProjectFile);
    OutData->SetStringField(TEXT("state"), State);
    OutData->SetBoolField(TEXT("running"), bRunning);
    OutData->SetBoolField(TEXT("success"), bSucceeded);
    OutData->SetNumberField(TEXT("errors"), ErrorCount);
    OutData->SetNumberField(TEXT("warnings"), WarningCount);
    OutData->SetArrayField(TEXT("events"), Events);
    OutData->SetBoolField(TEXT("events_truncated"), bEventsTruncated);
    OutData->SetStringField(TEXT("evidence_path"), EvidencePath);
    if (!ErrorMessage.IsEmpty()) OutData->SetStringField(TEXT("runner_error"), ErrorMessage);
    if (bRunning) OutData->SetNumberField(TEXT("elapsed_seconds"), FPlatformTime::Seconds() - StartedAt);
    else OutData->SetNumberField(TEXT("duration_seconds"), DurationSeconds);
    return true;
}

void FForgeBlueprintTests::Reset()
{
    Previews.Empty();
    if (bRunning)
    {
        // Never silently tear down an active Unreal automation test during module shutdown.
        UE_LOG(LogTemp, Error, TEXT("ForgeMCP Blueprint automation is still active during module shutdown; inspect Unreal's automation log."));
    }
}
