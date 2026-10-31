#pragma once

#include "CoreMinimal.h"
#include "Dom/JsonObject.h"

// Narrow bridge to two reviewed ForgeMCP disposable Blueprint automation tests.
// This is intentionally not a general Unreal automation or console endpoint.
class FForgeBlueprintTests
{
    struct FPreview
    {
        FString TestId;
        FString WorldPath;
        FString ProjectFile;
        double ExpiresAt = 0.0;
    };

    TMap<FString, FPreview> Previews;
    FString RunId;
    FString TestName;
    FString ProjectFile;
    FString State;
    FString EvidencePath;
    FString ErrorMessage;
    double StartedAt = 0.0;
    double Deadline = 0.0;
    double DurationSeconds = 0.0;
    bool bRunning = false;
    bool bSucceeded = false;
    bool bEventsTruncated = false;
    int32 ErrorCount = 0;
    int32 WarningCount = 0;
    TArray<TSharedPtr<FJsonValue>> Events;

    bool BuildResult(TSharedRef<FJsonObject> OutData) const;
    void Finish(bool bSuccess, const FString& Reason);

public:
    bool Handle(const FString& Command, const TSharedRef<FJsonObject>& Args,
        TSharedRef<FJsonObject> Data, FString& ErrorCode, FString& ErrorMessage);
    void Tick();
    void Reset();
};
