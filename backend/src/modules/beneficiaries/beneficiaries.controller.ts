import { UseGuards } from '@nestjs/common';
import { JwtAuthGuard } from '../../common/auth';
import { Body, Controller, ForbiddenException, Get, Param, Post, Query, ConflictException, NotFoundException, Req } from '@nestjs/common';
import { IsBoolean, IsEmail, IsOptional, IsString, IsDateString } from 'class-validator';
import { PrismaService } from '../../prisma.service';
class CreateBeneficiaryDto {
 @IsString() firstName:string; @IsString() lastName:string;
 @IsOptional() @IsString() externalId?:string;
 @IsOptional() @IsDateString() dateOfBirth?:string;
 @IsOptional() @IsString() gender?:string; @IsOptional() @IsString() phone?:string;
 @IsOptional() @IsEmail() email?:string; @IsOptional() @IsString() location?:string;
 @IsOptional() @IsString() educationLevel?:string;
 @IsBoolean() consentRecorded:boolean; @IsOptional() @IsBoolean() guardianConsent?:boolean;
}
@UseGuards(JwtAuthGuard)
@Controller('beneficiaries')
export class BeneficiariesController {
 constructor(private db:PrismaService){}
 @Get() async list(@Query('q') q?:string,@Query('projectId') projectId?:string,@Req() req?:any){ const assigned= req?.user?.role==='CENTRAL_ADMIN'?null:(await this.db.projectUser.findMany({where:{userId:req?.user?.sub},select:{projectId:true}})).map(x=>x.projectId); const allowed=projectId?(assigned===null||assigned.includes(projectId)?[projectId]:[]):assigned; return this.db.beneficiary.findMany({where:{...(q?{OR:[{beneficiaryCode:{contains:q,mode:'insensitive'}},{firstName:{contains:q,mode:'insensitive'}},{lastName:{contains:q,mode:'insensitive'}},{phone:{contains:q}}]}:{}),...(allowed!==null?{projectMemberships:{some:{projectId:{in:allowed}}}}:{})},include:{enrollments:{where:allowed===null?undefined:{projectId:{in:allowed}},include:{program:true,project:true}},projectMemberships:{where:allowed===null?undefined:{projectId:{in:allowed}},include:{project:true}}},orderBy:{createdAt:'desc'},take:100}); }
 @Get(':id') async get(@Param('id') id:string,@Req() req?:any){const assigned=req?.user?.role==='CENTRAL_ADMIN'?null:(await this.db.projectUser.findMany({where:{userId:req?.user?.sub},select:{projectId:true}})).map(x=>x.projectId);const b=await this.db.beneficiary.findUnique({where:{id},include:{enrollments:{where:assigned===null?undefined:{projectId:{in:assigned}},include:{program:true,project:true,events:{orderBy:{createdAt:'asc'}}}},projectMemberships:{where:assigned===null?undefined:{projectId:{in:assigned}},include:{project:true}},events:{include:{enrollment:{select:{projectId:true}}},orderBy:{createdAt:'desc'}},documents:assigned===null?true:{where:{enrollmentId:null}},recommendations:{where:assigned===null?undefined:{projectId:{in:assigned}},include:{program:true,project:true},orderBy:{evaluatedAt:'desc'}}}});if(!b)throw new NotFoundException('Beneficiary not found');if(assigned!==null&&!b.projectMemberships.some(m=>assigned.includes(m.projectId)))throw new ForbiddenException('You do not have access to this beneficiary');const events=assigned===null?b.events:b.events.filter(e=>{const pid=(e.metadata as any)?.projectId||e.enrollment?.projectId;return (pid&&assigned.includes(pid))||e.type==='BENEFICIARY_CREATED';});return {...b,events};}
 @Post() async create(@Body() dto:CreateBeneficiaryDto & {projectId?:string},@Req() req?:any){
  if(req?.user?.role!=='CENTRAL_ADMIN'&&!dto.projectId)throw new ForbiddenException('Select a project when registering a beneficiary');
  if(req?.user?.role!=='CENTRAL_ADMIN'&&dto.projectId&&!await this.db.projectUser.findUnique({where:{projectId_userId:{projectId:dto.projectId,userId:req?.user?.sub}}}))throw new ForbiddenException('You do not have access to the selected project');
  const phone=dto.phone?.replace(/\D/g,''); const email=dto.email?.trim().toLowerCase();
  const matches=await this.db.beneficiary.findMany({where:{OR:[...(dto.externalId?[{externalId:dto.externalId}]:[]),...(phone?[{phone}]:[]),...(email?[{email}]:[])]},select:{id:true,beneficiaryCode:true,firstName:true,lastName:true,phone:true,email:true,externalId:true}});
  if(matches.length) { if(req?.user?.role==='CENTRAL_ADMIN') throw new ConflictException({message:'Potential duplicate beneficiary. Review existing records before creating.',matches}); throw new ConflictException('A possible duplicate exists in the central beneficiary registry. Ask Central Admin to review it before creating another record.'); }
  const code=`NIR-${Date.now().toString().slice(-8)}`;
  const {projectId,...profile}=dto;
  return this.db.$transaction(async tx=>{
   const created=await tx.beneficiary.create({data:{...profile,phone,email,beneficiaryCode:code,dateOfBirth:dto.dateOfBirth?new Date(dto.dateOfBirth):undefined,events:{create:{type:'BENEFICIARY_CREATED',title:'Beneficiary registered',description:'Initial beneficiary profile created',metadata:{projectId:projectId??null}}}}});
   if(projectId){const project=await tx.project.findUnique({where:{id:projectId}});if(!project||!project.isActive)throw new NotFoundException('Active project not found');await tx.projectBeneficiary.create({data:{projectId,beneficiaryId:created.id}});}
   return created;
  });
 }
}
