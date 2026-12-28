// SPDX-License-Identifier: MIT
#pragma once
#include "CoreMinimal.h"
#include "Dom/JsonObject.h"
#include "MaterialShared.h"
#include "UObject/WeakObjectPtr.h"

class UMaterial;

// Editor-only, authenticated dispatch. No graph deletion or replacement.
class FForgeMaterials
{
    struct FPreview
    {
        TSharedPtr<FJsonObject> Recipe;
        FString Fingerprint;
        bool bCreate;
        double Expires;
    };
    TMap<FString, FPreview> Previews;
    // Only the reviewed photosphere can overwrite an existing file, with verified recovery.
    TMap<FString, FString> SolarBackup;
    FString SolarFingerprint;
    TMap<FString, TWeakObjectPtr<UMaterial>> Created;
    TMap<FString, FString> Validated;
    // Positive engine-result evidence is pinned to the exact map, never a stale hash.
    TMap<FString, TRefCountPtr<FMaterialShaderMap>> CompletionProof;
public:
    bool Handle(const FString& Command, const TSharedRef<FJsonObject>& Args,
        TSharedRef<FJsonObject> Data, FString& Code, FString& Message);
    void Reset() { SolarBackup.Empty(); SolarFingerprint.Empty(); Previews.Empty(); Created.Empty(); Validated.Empty(); CompletionProof.Empty(); }
};
