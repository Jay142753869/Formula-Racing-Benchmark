// Copyright Formula-Racing-Benchmark. All Rights Reserved.

#include "FormulaInstancedPropActor.h"
#include "Components/HierarchicalInstancedStaticMeshComponent.h"

AFormulaInstancedPropActor::AFormulaInstancedPropActor()
{
	PrimaryActorTick.bCanEverTick = false;

	HISMComponent = CreateDefaultSubobject<UHierarchicalInstancedStaticMeshComponent>(TEXT("HISMComponent"));
	SetRootComponent(HISMComponent);
	HISMComponent->SetMobility(EComponentMobility::Static);
	HISMComponent->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	HISMComponent->SetCastShadow(true);
}
