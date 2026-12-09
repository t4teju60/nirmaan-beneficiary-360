import { UseGuards } from '@nestjs/common';
import { JwtAuthGuard } from '../../common/auth';
import { Controller, Get, Req } from '@nestjs/common';
import { PrismaService } from '../../prisma.service';
@UseGuards(JwtAuthGuard)
@Controller('analytics') export class AnalyticsController {
 constructor(private db:PrismaService){}
 @Get('dashboard') async dashboard(@Req() req:any){const assigned=req.user?.role==='CENTRAL_ADMIN'?null:(await this.db.projectUser.findMany({where:{userId:req.user.sub},select:{projectId:true}})).map(x=>x.projectId);const projectWhere=assigned===null?{}:{projectId:{in:assigned}};const beneficiaryWhere=assigned===null?{}:{projectMemberships:{some:{projectId:{in:assigned}}}};const [beneficiaries,programs,enrollments,completed,pending,byProgram]=await Promise.all([this.db.beneficiary.count({where:beneficiaryWhere}),this.db.program.count({where:{isActive:true,...(assigned===null?{}:{projectLinks:{some:{projectId:{in:assigned}}}})}}),this.db.enrollment.count({where:projectWhere}),this.db.enrollment.count({where:{...projectWhere,status:'COMPLETED'}}),this.db.eligibilityResult.count({where:{...projectWhere,status:'PENDING'}}),this.db.program.findMany({where:{isActive:true,...(assigned===null?{}:{projectLinks:{some:{projectId:{in:assigned}}}})},select:{id:true,name:true,enrollments:{where:projectWhere,select:{status:true}}}})]);return {beneficiaries,programs,enrollments,completed,pendingRecommendations:pending,byProgram:byProgram.map(p=>({program:p.name,total:p.enrollments.length,completed:p.enrollments.filter(e=>e.status==='COMPLETED').length}))};}
}
