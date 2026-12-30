// Copyright Formula-Racing-Benchmark. All Rights Reserved.

#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "FormulaInstancedPropActor.generated.h"

class UHierarchicalInstancedStaticMeshComponent;

/**
 * Lightweight native C++ container actor owning a HierarchicalInstancedStaticMeshComponent
 * (HISM) as its serialized RootComponent. Spawned by setup_ue5_project.py to batch trees,
 * brake boards, and sponsor billboards per sector with clean .umap serialization and
 * per-cluster culling / LOD support.
 */
UCLASS(Blueprintable)
class FORMULABENCHMARK_API AFormulaInstancedPropActor : public AActor
{
	GENERATED_BODY()

public:
	AFormulaInstancedPropActor();

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "Components")
	TObjectPtr<UHierarchicalInstancedStaticMeshComponent> HISMComponent;
};
